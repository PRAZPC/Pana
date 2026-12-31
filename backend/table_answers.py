"""Resolve tabular comparisons by observation and column, never by token position."""

import re
from decimal import Decimal

from .db import CASE
from .direct import Brief, topic
from .evidence import dates, has
from .grounded import CURRENT, PREVIOUS
from .measurements import day, period
from .passages import FAMILY, GENERIC, POSSIBLE, REPORTED, need, tokenize
from .retrieval import blocked


def column(s, pattern):
    values = [v for c, v in zip(s.columns[1:], s.cells[1:]) if has(pattern, c)]
    return values[0] if len(values) == 1 else ""


def field_value(s, pattern=CURRENT):
    text = (
        column(s, pattern) if s.columns else (s.cells[1] if len(s.cells) == 2 else "")
    )
    unit = column(s, r"^units?$")
    if (
        unit
        and text
        and re.fullmatch(r"\d+(?:\.\d+)?(?:\s*\((?:high|low|H|L)\))?", text, re.I)
    ):
        text += " " + unit
    return text


def amount(text):
    m = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*(?:\((?:high|low|H|L)\)\s*)?([a-zA-Zµ°%][a-zA-Zµ°%0-9²³./^ ]*)",
        text,
        re.I,
    )
    if m:
        return Decimal(m[1]), m[2].strip()


def difference(first, last):
    a, b = amount(first), amount(last)
    if not a or not b:
        return "The recorded findings were the same." if first == last else ""
    if "".join(a[1].split()) != "".join(b[1].split()):
        return "The units differ, so I can’t calculate a change."
    delta = b[0] - a[0]
    if not delta:
        return "The reading stayed the same."
    unit = "percentage points" if a[1] == "%" else a[1]
    return f"That’s {abs(delta)} {unit} {'lower' if delta < 0 else 'higher'}."


def readable(text):
    text = re.sub(
        r"(?<=\d)\s*(?:°\s*C|degrees?\s+C(?:elsius)?|deg\s*C)\b",
        " °C",
        text,
        flags=re.I,
    )
    return re.sub(r"(?<=\d)\s*m\s*(?:\^?2|²)\b", " m²", text)


def finding(text):
    """Only explicit descriptions of sensation can answer a question about feeling."""
    if has(
        r"\b(?:possible|possibly|uncertain|likely|not|reported|may|suspect\w*|left|right|except|variable|patchy|but|unless|abnormal|loss|numb\w*)\b",
        text,
    ):
        return ""
    qualities = {
        "normal": r"normal|intact|preserved",
        "reduced": r"reduced|diminished|decreased|impaired",
        "absent": r"absent|lost",
    }
    matches = []
    for word, pattern in qualities.items():
        if any(
            re.fullmatch(
                rf"(?:sensation|feeling)(?: was| is)? (?:{pattern})|(?:{pattern}) (?:sensation|feeling)",
                part.strip(" ."),
                re.I,
            )
            for part in re.split("[,;]", text)
        ):
            matches.append(word)
    return matches[0] if len(matches) == 1 else ""


def paired_result(label, first, last, rows, question=""):
    when, x = first
    until, y = last
    a, b = amount(x), amount(y)
    subject = label if label.isupper() or not label.istitle() else label.lower()
    if a and b:
        message = difference(x, y)
        if "units differ" in message:
            lead = f"Your {subject} was {x} {when} and {y} {until}. {message}"
        elif a[0] == b[0]:
            lead = f"Your {subject} stayed the same: {x} {when} and {y} {until}."
        else:
            delta = abs(b[0] - a[0])
            unit = "percentage points" if a[1] == "%" else a[1]
            direction = "lower" if b[0] < a[0] else "higher"
            lead = f"Your {subject} was {delta} {unit} {direction}, from {x} {when} to {y} {until}."
        if has(r"\b(?:temp|temperature)\b", label):
            lead = re.sub(r"(?<=\d)\s+C\b", " °C", lead)
        lead = readable(lead)
    else:
        left, right = finding(x), finding(y)
        if (
            left
            and right
            and has(r"\b(?:feeling|sensation|numb\w*|sensitiv\w*)\b", question)
        ):
            lead = f"The checks of your {subject} recorded {left} feeling {when} and {right} feeling {until}."
            if left == right:
                lead = f"The checks {when} and {until} both recorded {left} feeling in your {subject}."
                if (
                    left == "normal"
                    and has(r"\b(?:lost|loss|numb\w*|reduced|decreased)\b", question)
                    and not has(
                        r"\b(?:not|never|no|without|or|either|now|ever|always|currently|still|only|worse|better)\b",
                        question,
                    )
                    and has(r"^(?:do|did|was|were|had|have|is|are)\b", question)
                ):
                    lead = "No. " + lead
        elif x == y:
            lead = f"The finding for your {subject} was the same {when} and {until}: {x.rstrip('.')}."
        else:
            lead = f"For your {subject}, the finding {when} was “{x.rstrip('.')}”. It was “{y.rstrip('.')}” {until}."
    return Brief("What changed", lead, rows, "comparison")


def compare_table(req, rows):
    q = req.question
    inpatient = has(r"\b(?:admi\w*|arrival|entry)\b", q) and has(
        r"discharg|leaving|left", q
    )
    if not (
        req.compare
        or inpatient
        or len(req.months) > 1
        or has(
            r"\b(?:chang\w*|differ\w*|went|increase\w*|decrease\w*|fell|rose|from .+ to|over time|trend)\b",
            q,
        )
    ):
        return None
    n = need(req)
    if (
        n.own
        or req.general
        or topic(q)
        or has(
            r"goal|target|normal|family|medicin|prescri|dosage|\bdose|allerg|should|safe",
            q,
        )
    ):
        return None
    # A comparison of a requested attribute (e.g. a brand or a serial
    # number) cannot be answered from an arbitrary row with a matching noun.
    if set(n.facets) - {"quantity", "admission", "discharge"}:
        return None
    focus = n.focus - GENERIC
    inside = period(req, rows)
    groups = {}
    for s in rows:
        if (
            s.kind != "document"
            or not s.cells
            or not s.date
            or s.date > CASE
            or blocked(s.excerpt + " " + s.context)
        ):
            continue
        if has(FAMILY + "|" + POSSIBLE + "|" + REPORTED, s.section + " " + s.excerpt):
            continue
        name = s.cells[0]
        # A parenthesised abbreviation can name the same test on an older form.
        keys = tokenize(name)
        aliases = {v.lower() for v in re.findall(r"\(([A-Z][A-Za-z0-9]{1,10})\)", name)}
        if (
            not keys
            or not focus
            or not (
                keys <= focus
                or aliases & focus
                or tokenize(re.sub(r"\([^)]*\)", "", name)) == focus
            )
        ):
            continue
        if inpatient:
            a, b = (
                field_value(s, "admission|arrival"),
                field_value(s, "discharge|departure"),
            )
            if a and b and inside(s.date):
                if any(
                    prev.doc == s.doc and prev.page == s.page and prev.end == s.end
                    for prev, _, _ in groups.get(name.lower(), [])
                ):
                    continue
                groups.setdefault(name.lower(), []).append((s, a, b))
            continue
        value = field_value(s)
        if (
            not value
            or len(value) > 140
            or has(r"not recorded|not available|not measured|pending", value)
        ):
            continue
        key = next(
            iter(aliases & focus), re.sub(r"\s*\([^)]*\)", "", name).strip().casefold()
        )
        groups.setdefault(key, []).append((s, value, field_value(s, PREVIOUS)))
    if len(groups) != 1:
        return None
    group = next(iter(groups.values()))
    valid = [x for x in group if inside(x[0].date)]
    if not valid:
        return None
    if inpatient:
        if len(valid) != 1:
            return None
        s, x, y = valid[0]
        return paired_result(
            s.cells[0], ("on admission", x), ("at discharge", y), [s], q
        )
    if len(req.months) >= 2:
        valid = [x for x in valid if int(x[0].date[5:7]) in req.months]
    if not valid:
        return None
    valid.sort(key=lambda x: x[0].date)
    s, y, prior = valid[-1]
    if len(valid) == 1 and prior:
        # Resolve the prior observation using a dated header, never a
        # coincidental value in another panel.
        header = [
            z
            for z in rows
            if z.doc == s.doc
            and z.page == s.page
            and z.start < s.start
            and s.start - z.end < 450
            and re.fullmatch(r"[\s(]*\d{4}-\d\d-\d\d[\s)]*", z.excerpt)
        ]
        earlier = next(iter(dates(header[-1].excerpt)), None) if header else None
        match = [
            r
            for r in group
            if r[0].date == earlier and r[0].date < s.date and r[1] == prior
        ]
        if len(match) == 1 and (len(req.months) < 2 or int(earlier[5:7]) in req.months):
            valid.insert(0, match[0])
        elif len(req.months) < 2 and has(
            "previous|prior|earlier|changed?|difference", q
        ):
            return paired_result(
                s.cells[0], ("previously", prior), ("on " + day(s.date), y), [s], q
            )
    if len(valid) < 2:
        if len(req.months) < 2:
            return None
        return Brief(
            "One recorded finding",
            f"On {day(s.date)}, the entry for {s.cells[0]} was “{y.rstrip('.')}”.",
            [s],
            "partial",
            "I couldn’t verify a matching finding for the other month.",
        )
    first, x, _ = valid[0]
    if any(
        len({v for z, v, _ in valid if z.date == item.date}) > 1 for item in [first, s]
    ):
        return Brief(
            "Different entries",
            " ".join(
                dict.fromkeys(
                    f"{z.title} on {day(z.date)} lists {v.rstrip('.')}."
                    for z, v, _ in valid
                )
            )
            + " The entries disagree for the same date. I can’t establish which reading is correct.",
            [z for z, v, _ in valid],
            "comparison",
        )
    if first.date == s.date:
        return None
    return paired_result(
        s.cells[0],
        ("on " + day(first.date), x),
        ("on " + day(s.date), y),
        [first, s],
        q,
    )
