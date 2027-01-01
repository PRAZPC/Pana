"""Observation extraction from verified rows, independent of document order."""

import re
from calendar import month_abbr, month_name
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache

from .db import CASE
from .evidence import Source, dates, has
from .ingest import LAB, VISIT


def day(value):
    d = date.fromisoformat(value)
    return f"{d.day} {month_name[d.month]} {d.year}"


def hospital_boundary(q):
    """A stay can be the boundary of a different event, not its location."""
    return has(
        r"\b(?:before|prior to|after|since)\s+"
        r"(?:(?:my|the|that|being|i was|i left|leaving|going to|i went to|i got to|i was taken to)\s+)*"
        r"(?:hospital|admission|admitted|discharge[d]?)\b",
        q,
    )


def period(req, rows):
    """Use the event, not a comparison column or a planned future date."""
    q = req.question
    months = req.months
    year = next(
        iter(req.years),
        max(
            (
                s.date[:4]
                for s in rows
                if s.date and s.date <= CASE and int(s.date[5:7]) in months
            ),
            default=CASE[:4],
        ),
    )
    match = re.search(r"\b\d{4}-\d\d-\d\d\b", q)
    start = end = match[0] if match else None
    if not start and months:
        start = f"{year}-{min(months):02d}"
        end = f"{year}-{max(months):02d}"
        if len(months) == 1:
            name = rf"(?:{month_abbr[months[0]]}|{month_name[months[0]]})"
            n = re.search(
                rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{name}\b|\b{name}\s+(\d{{1,2}})(?!\d)",
                q,
                re.I,
            )
            if n:
                start = end = start + f"-{int(n[1] or n[2]):02d}"
    if not start and req.years:
        start, end = min(req.years), max(req.years)
    # Restrict dates only if the relation is to the hospital event itself.
    if hospital_boundary(q):
        visits = [
            s.date
            for s in rows
            if s.date
            and has(r"\b(?:hospital|inpatient)\b", s.title)
            and (not months or int(s.date[5:7]) in months)
        ]
        if visits:
            start = end = min(visits)
        elif months:
            # A named month can be the requested visit, rather than the event.
            return lambda d: bool(d and start <= d[: len(start)] <= end)

    def includes(d):
        if not start:
            return True
        if not d:
            return False
        d = d[: len(start)]
        if has("before and after", q):
            return True
        if has(r"\b(before|prior to)\b", q):
            return d < start
        if has(r"\bafter\b", q):
            return d > end
        if has(r"\bsince\b|\bfrom\b.*(?:today|now|onward)", q):
            return d >= start
        if has(r"\buntil\b|\bthrough\b", q):
            return d <= end
        return start <= d <= end

    return includes


@dataclass(frozen=True)
class Reading:
    source: Source
    value: str
    unit: str
    qualifier: str = ""

    @property
    def date(self):
        if self.qualifier in ("admission", "discharge"):
            header = self.source.context + " " + self.source.excerpt
            found = re.search(
                self.qualifier + r"(?: date| on)?\s*[:·-]?\s*(\d{4}-\d\d-\d\d)",
                header,
                re.I,
            )
            if found and found[1] in dates(header):
                return found[1]
            if self.qualifier == "admission":
                return None
        return self.source.date

    @property
    def text(self):
        if not self.unit:
            return self.value + " (unit not stated)"
        return self.value + ("" if self.unit == "%" else " ") + self.unit


MEASURES = {
    "Blood pressure": r"\b(?:blood pressure|bp)\b",
    "Weight": r"\b(?:weight|weigh(?:s|ed)?|kg)\b",
    "HbA1c": r"\b(?:hba1c|a1c)\b",
    "Fasting glucose": r"\b(?:fasting (?:blood |plasma )?(?:glucose|sugar)|glucose.{0,15}fasting|fbs|fpg)\b",
    "Glucose": r"\b(?:glucose|fbs|fpg)\b",
    "Cholesterol": r"\b(?:total )?cholesterol\b",
    "LDL": r"\bldl\b",
    "HDL": r"\bhdl\b",
}
PREVIOUS = r"\b(?:previous|prior|earlier|last visit)\b"
FUTURE = r"\b(?:goal|target|aim for|plan to|next visit|reference range|desired|not recorded|no reading)\b"
NUMBER = r"(?<![\d./-])\d+(?:\.\d+)?(?![\d./-])"
LAB_UNIT = r"%|(?:mg|mmol|µmol|g)\s*/\s*d?l\b"


@lru_cache(maxsize=512)
def readings(s, subject):
    text = s.excerpt
    if not s.date or s.date > CASE or s.kind != "document":
        return ()
    field = re.search(MEASURES[subject], text, re.I)
    if not field:
        return ()
    if subject == "Blood pressure":
        out = []
        units = re.search(r"\b(?:mm\s*hg|kpa)\b", text, re.I)
        if not units:
            return ()
        # A unit printed beside one result does not automatically
        # qualify every other ratio in the excerpt.
        header_unit = re.match(r"\s*\(\s*(mm\s*hg|kpa)\s*\)", text[field.end() :], re.I)
        # Tables place both observation labels before both values. A second
        # column in a comparison table is not a repeat reading on the visit date.
        head = text[: field.start()]
        current = re.search(r"\b(?:today|current)\b", head, re.I)
        previous = re.search(
            PREVIOUS + r"|\b(?:" + "|".join(month_name[1:]) + r")\b|\d{4}-\d\d-\d\d",
            head,
            re.I,
        )
        column = None
        if current and previous:
            column = int(previous.start() < current.start())
        hospital = has("admission|admitted", head) and has("discharge", head)
        last = 0
        for m in re.finditer(r"\b(\d{2,3})\s*/\s*(\d{2,3})\b", text):
            prefix = text[last : m.start()]
            last = m.end()
            if has(FUTURE, prefix) or column is None and has(PREVIOUS, prefix):
                continue
            if has(
                r"\b(?:no|not|without)\s+(?:blood pressure|bp|measurement|reading)",
                prefix,
            ):
                continue
            mark = next(
                (
                    k
                    for k, rx in [
                        ("discharge", "discharge"),
                        ("admission", "admission|admitted"),
                        ("repeat", "repeat|second|recheck|again"),
                    ]
                    if has(rx, prefix)
                ),
                "",
            )
            if hospital and len(out) < 2:
                mark = ("admission", "discharge")[len(out)]
            explicit = re.match(r"\s*(mm\s*hg|kpa)\b", text[m.end() :], re.I)
            unit_match = explicit or header_unit
            unit = ""
            if unit_match:
                unit = "mmHg" if has("hg", unit_match[1]) else "kPa"
            out.append(Reading(s, m[1] + "/" + m[2], unit, mark))
        if column is not None:
            return tuple(out[column : column + 1])
        return tuple(out)
    if subject == "Weight":
        if not has(r"\bweigh(?:t|ed|s)?\b", text) or has(
            r"\b(?:lost|gained|loss of)\s*\d", text
        ):
            return ()
        weight = re.search(
            r"(\d+(?:\.\d+)?)\s*(kg|lb[s]?|kilograms?|pounds?)\b", text, re.I
        )
        if not weight or has(
            FUTURE + "|" + PREVIOUS, text[max(0, weight.start() - 28) : weight.start()]
        ):
            return ()
        return (Reading(s, weight[1], weight[2]),)
    # A row may put units after both columns. Never treat the range as a result.
    if s.title not in (LAB, VISIT):
        return ()
    # Panels often name the category before the actual table header.
    if subject == "Cholesterol":
        total = re.search(r"\btotal cholesterol\b", text, re.I)
        if total:
            field = total
        elif has(r"\b(?:ldl|hdl)\b", text[: field.start()]):
            return ()
    field_text = text[field.end() :]
    if has(r"^(?:.*\b)?(?:goal|target|range)\b", text[: field.start()]) and not has(
        "result", text[: field.start()]
    ):
        return ()
    if (
        s.title == VISIT
        and not s.context
        and has(r"assessment|diagnos|impression", text)
    ):
        return ()
    unit = re.search("%" if subject == "HbA1c" else LAB_UNIT, field_text, re.I)
    if not unit:
        return ()
    values = re.split(
        r"\b(?:range|reference|goal|target|normal|previous|prior)\b",
        field_text,
        1,
        flags=re.I,
    )[0]
    numbers = re.findall(NUMBER, values)
    if not numbers:
        return ()
    header = s.context or text[: field.start()]
    reverse = has(PREVIOUS + r".{0,56}(?:today|current|result)", header)
    if reverse and len(numbers) < 2:
        return ()
    if s.title == VISIT and not s.context and len(numbers) > 1:
        return ()
    if (
        s.title == LAB
        and not has("result|current|today", header)
        and not re.match(
            r"\s*[:=-]?\s*\d+(?:\.\d+)?\s*(?:" + LAB_UNIT + ")", field_text, re.I
        )
    ):
        return ()
    return (Reading(s, numbers[int(reverse)], unit[0]),)


def observations(req, rows, subject, comparison):
    inside = period(req, rows)
    series = []
    q = req.question
    for s in rows:
        if (
            has(r"\b(?:visit|clinic|check.up)s?\b", q)
            and not comparison
            and s.title != VISIT
        ):
            continue
        points = [
            p
            for p in readings(s, subject)
            if p.date and p.date <= CASE and inside(p.date)
        ]
        if not points:
            continue
        if has("at admission|on admission|when admitted|when i was admitted", q):
            points = [p for p in points if p.qualifier == "admission"]
        elif has("discharge", q):
            points = [p for p in points if p.qualifier == "discharge"]
        if points:
            series.extend(points)
    series.sort(key=lambda p: (p.date, p.source.start))
    # Prefer a measured visit over a prescription repeating the same value.
    visits = [p for p in series if p.source.title == VISIT]
    if (
        visits
        and subject in ("Weight", "Blood pressure")
        and not (
            comparison
            and (req.months or req.years)
            and len({p.date for p in series}) > 1
        )
    ):
        series = [
            p for p in series if p.source.title == VISIT or "Hospital" in p.source.title
        ]
    if not comparison and series:
        when = series[0 if has(r"\b(first|earliest|initial|oldest)\b", q) else -1].date
        series = [p for p in series if p.date == when]
    return series


def describe(series, subject):
    a, b = series[0], series[-1]
    first, last = day(a.date), day(b.date)
    if first == last:
        if len(series) > 1:
            return (
                f"{day(b.date)}: "
                + ", ".join(
                    (p.qualifier + " " if p.qualifier else "") + p.text for p in series
                )
                + "."
            )
        return f"Your {subject} was {b.text} on {last}."
    lead = f"{subject} went from {a.text} on {first} to {b.text} on {last}."
    if not a.unit or not b.unit:
        return f"{first}: {a.text}. {last}: {b.text}. I couldn’t verify matching units."
    if a.unit != b.unit:
        return f"{first}: {a.text}. {last}: {b.text}. The units differ."
    if subject == "Blood pressure":
        changes = [
            int(x) - int(y) for x, y in zip(b.value.split("/"), a.value.split("/"))
        ]
        direction = (
            "Both numbers were lower"
            if max(changes) < 0
            else "Both numbers were higher"
            if min(changes) > 0
            else "The two readings were the same"
            if not any(changes)
            else "The two numbers did not change in the same direction"
        )
        return f"{direction} at the last reading. " + lead
    if "/" not in b.value:
        diff = Decimal(b.value) - Decimal(a.value)
        if not diff:
            return f"Your {subject.lower() if subject.istitle() else subject} stayed the same at {a.text} on {first} and {last}."
        if subject == "Weight":
            return f"Your recorded weight {'fell' if diff < 0 else 'rose'} by {abs(diff)} {a.unit}, from {a.text} on {first} to {b.text} on {last}."
        unit = "percentage points" if a.unit == "%" else a.unit
        return lead + f" That’s {abs(diff)} {unit} {'lower' if diff < 0 else 'higher'}."
    return lead
