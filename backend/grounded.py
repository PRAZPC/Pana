"""Compose from independently admitted clauses. A generated ID alone proves nothing."""

import re

from .db import CASE
from .direct import (
    ADMIT,
    ALLERGY,
    HABIT,
    RELATIVE,
    STOPPED,
    Brief,
    comparison,
    missing,
    recorded_list,
    screening_plan,
    strip_lookup,
    topic,
)
from .evidence import has
from .measurements import day
from .model import Draft, EvidenceSet, ModelError
from .passages import (
    FACETS,
    GENERIC,
    NEGATIVE,
    POSSIBLE,
    REPORTED,
    need,
    search,
    tokenize,
)
from .retrieval import tokens
from .sufficiency import STRENGTH

UNIT = (
    r"(?:%|°[CF]|[a-zµ]+/(?:d?l|min)|mm\s*hg|bpm|kg|lbs?|cm|mm|mg|ml|mmol|mcg|units?)"
)
MEASURE = rf"(?<![.\d])\d+(?:\.\d+)?(?:/\d+)?\s*{UNIT}(?!\w)"
PREVIOUS = r"\b(?:previous|prior|earlier|last visit)\b"
CURRENT = r"\b(?:today|current|result|value)\b"


def capitalize(text):
    return text[:1].upper() + text[1:]


def sentence(text):
    return capitalize(text.strip(" .")) + "."


def as_sentence(s, field=None, previous=False):
    """No preview truncation. Preserve entire scoped clauses, never raw table headers."""
    text = s.excerpt.strip(" .")
    if s.note:
        return "You wrote: “" + s.excerpt + "”"
    if s.is_heading or not text or len(text) > 270 or text == s.section:
        return ""
    if s.columns:
        pairs = list(zip(s.columns[1:], s.cells[1:]))
        if field and field not in ("date", "size"):
            pairs2 = [
                (c, v) for c, v in pairs if has(field, c) or has(FACETS[field], v)
            ]
            if len(pairs2) == 1:
                col, val = pairs2[0]
                if field in ("admission", "discharge") and not has(MEASURE, val):
                    return ""
                if field == "dose" and not has(STRENGTH, val):
                    return ""
                if field == "frequency" and not has(FACETS[field], val):
                    return ""
                return sentence(
                    f"The recorded {col.lower()} for {s.cells[0]} was {val}"
                )
        relevant = [
            (c, v) for c, v in pairs if has(PREVIOUS if previous else CURRENT, c)
        ]
        if previous and not relevant and any(has(CURRENT, c) for c, v in pairs):
            relevant = [
                (c, v)
                for c, v in pairs
                if has(
                    r"\d{4}|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b",
                    c,
                )
                and not has(CURRENT, c)
            ]
        if len(relevant) != 1:
            if (
                not field
                and not previous
                and has(STRENGTH, s.excerpt)
                and not has(NEGATIVE, s.excerpt)
            ):
                return sentence(
                    "The record lists "
                    + s.cells[0]
                    + " with "
                    + " and ".join(
                        c.lower() + " of " + v for c, v in pairs if v.strip()
                    )
                )
            return ""
        _, value = relevant[0]
        units = next((v for c, v in pairs if has(r"\bunits?\b", c)), "")
        if re.fullmatch(r"[\d./]+", value) and not units:
            return ""
        if units and not value.endswith(units):
            value += " " + units
        if previous:
            return sentence(
                f"The previous {s.cells[0]} result listed in the {day(s.date)} report was {value}"
            )
        return sentence(f"Your {s.cells[0]} result was {value} on {day(s.date)}")
    if previous and not has(PREVIOUS, text):
        return ""
    if len(s.cells) > 2:
        return ""
    if s.kind == "leaflet":
        return "The leaflet says: " + sentence(text)
    if s.section and has(POSSIBLE, s.section) and not has(POSSIBLE, text):
        return "The record lists these as possible effects: " + text + "."
    if has(r"^next .+ recommended", text):
        return sentence(
            re.sub(
                r"^next (.+?) recommended",
                r"The next \1 is recommended",
                text,
                flags=re.I,
            )
        )
    if has(REPORTED, text):
        text = re.sub(
            r"^(?:the )?patient (reported|reports|said|states)\b",
            r"You \1",
            text,
            flags=re.I,
        )
        return sentence(text)
    if s.section and has(REPORTED, s.section):
        return "The record describes this as reported: " + text + "."
    pair = re.fullmatch(r"([^:]{2,48}):\s*(.+)", text)
    if pair or len(s.cells) == 2:
        key, value = pair.groups() if pair else s.cells
        if len(key) > 44 or not value.strip():
            return ""
        if has(r"plan|instructions|advice|recommend|precaution", key):
            return (
                sentence(
                    f"The recorded {key.lower()} was to {value[:1].lower() + value[1:]}"
                )
                if has(r"^(bring|use|take|carry|repeat|return|avoid)\b", value)
                else sentence(f"The record lists this under {key.lower()}: {value}")
            )
        if has(POSSIBLE, key):
            return sentence(f"The listed possible effects were {value}")
        if has(r"^(?:symptoms|findings|assessment|history|diagnosis|impression)$", key):
            return sentence(f"The clinician recorded {value}")
        if has(r"allerg", key):
            return sentence(f"Your record lists {value} under allergies")
        if has(r"^\d", value) and not has("dose", key) and s.date:
            return sentence(f"Your recorded {key} was {value} on {day(s.date)}")
        if field == "site" and has(r"^(?:left|right)\b", value):
            return sentence("The recorded site was your " + value.lower())
        return sentence(f"The recorded {key.lower()} was {value}")
    if has(
        r"^(?:bring|carry|take|avoid|use|return|repeat|stop|continue|start|apply|keep|do not|check)\b",
        text,
    ):
        return sentence("The instructions say to " + text[0].lower() + text[1:])
    if has(STRENGTH, text):
        return sentence("The record lists " + text)
    measurement = re.fullmatch(
        r"([a-zA-Z][a-zA-Z -]{0,36}?)\s+(" + MEASURE + ")", text, re.I
    )
    if (
        measurement
        and s.date
        and not has(r"\b(?:measured|was|is|were|at|about|by|from|to)\b", measurement[1])
    ):
        return sentence(
            f"Your {measurement[1].lower() if measurement[1].istitle() else measurement[1]} was {measurement[2]} on {day(s.date)}"
        )
    if has(r"^(?:denies|denied)\b", text):
        return sentence(re.sub(r"^(?:denies|denied)\b", "You denied", text, flags=re.I))
    if has(r"^(?:no|without|negative for)\b", text):
        return sentence("The note records " + text[0].lower() + text[1:])
    if has(r"^(?:the patient|patient) ", text):
        return sentence(
            re.sub(r"^(?:the )?patient\b", "You", text, flags=re.I).replace(
                "You was ", "You were "
            )
        )
    if has(
        r"\b(?:was|were|measured|showed|found|recommended|reported|confirmed|noted|revealed|had|remains|is|are|has)\b",
        text,
    ):
        return sentence(text)
    if len(text.split()) < 2:
        return ""
    return sentence("The note describes " + text[0].lower() + text[1:])


def verified(draft, items):
    """Admit a complete aligned statement, never a bag of matching words.
    Safe paraphrases are explicit transformations of that very same clause.
    Reordering tokens can swap doses, subjects, laterality or negation.
    """
    if (
        not isinstance(draft, Draft)
        or draft.status != "supported"
        or draft.uncertainty
        or len(draft.sources) != 1
    ):
        return None
    key = draft.sources[0]
    if key not in items:
        return None
    source, answer = items[key]

    def canonical(t):
        return " ".join(t.strip(" .").split())

    allowed = {canonical(answer)}
    raw = source.excerpt
    if (
        not source.cells
        and not source.note
        and source.kind == "document"
        and not has(POSSIBLE + "|" + REPORTED, source.section + " " + raw)
        and not has(
            r"[:;]|\b(?:should|take|stop|start|use|avoid|increase|decrease)\b", raw
        )
        and not has(STRENGTH, raw)
        and len(raw) < 160
    ):
        if has(r"\b(?:measured|was|were|showed|found|revealed)\b", raw):
            allowed.add(canonical(sentence(re.sub(r"^(?:A|An) ", "The ", raw))))
        allowed.add(canonical("Your record notes " + raw[:1].lower() + raw[1:]))
        # A single nominal finding can be turned into a sentence without
        # permitting a changed side, organ, severity, or negation.
        finding = re.fullmatch(r"([A-Za-z]+) in the (left|right) ([A-Za-z]+)[.]?", raw)
        if finding:
            name, side, part = finding.groups()
            if name.casefold() == "swelling":
                allowed.add(f"The {side} {part} was swollen")
                allowed.add(f"Your {side} {part} was swollen")
            allowed.add(f"The {name.lower()} was in the {side} {part}")
    if not canonical(draft.answer) or canonical(draft.answer) not in allowed:
        return None
    return Brief("From your records", sentence(draft.answer), [source])


def relevant_draft(choices, select):
    items = {str(i): (c.source, text) for i, (c, text) in enumerate(choices[:3])}
    payload = EvidenceSet({str(i): c.preview for i, (c, _) in enumerate(choices[:3])})
    try:
        draft = select(payload)
    except ModelError as exc:
        if str(exc) != "invalid":
            raise
        return None
    return verified(draft, items)


def compare_rows(req, n, rows):
    """Compare identically named row labels across independent observations."""
    focus = n.focus - GENERIC
    if not focus or focus & {"medicine", "vaccine"} or n.own or n.previous or n.facets:
        return None
    points = {}
    for c in search(req, n, rows):
        src = c.source
        if (
            src.note
            or not src.date
            or not has(MEASURE, src.excerpt)
            or has(NEGATIVE + "|" + REPORTED, src.excerpt)
        ):
            continue
        label = (
            src.cells[0]
            if src.cells
            else re.split(r"[:\d]", src.excerpt, maxsplit=1)[0]
        )
        if tokenize(label) != focus:
            continue
        text = as_sentence(src)
        if not text:
            continue
        if src.date in points and text != points[src.date][1]:
            return Brief(
                "Different readings",
                points[src.date][1] + " " + text,
                [points[src.date][0], src],
                "comparison",
                "The same date has different readings. I can't establish which is correct.",
            )
        points[src.date] = (src, text)
    if len(points) < 2:
        return None
    order = [points[d] for d in sorted(points)]
    first, last = order[0], order[-1]
    return Brief(
        "Change over time", first[1] + " " + last[1], [first[0], last[0]], "comparison"
    )


def section_request(req, n):
    """Keep event scope and relationships separate from single-row attributes."""
    q = req.question
    facets = set(n.facets)
    if n.own or n.previous:
        return False
    if topic(q) and facets == {"quantity"} and comparison(q):
        # The requested quantity is a difference, not a value on one row.
        return True
    # One matching row cannot answer a request spanning both settings.
    if (
        has(r"\bhospital\b", q)
        and has(r"\bclinic\b", q)
        and has(r"\b(?:and|both|versus|compared|between)\b", q)
    ):
        return True
    terms = tokens(q)
    if "medicine" in terms and has(ADMIT + r"|\bdischarg\w*", q):
        if facets == {"discharge"}:
            return True
        if "cause" in facets and facets <= {"cause", "date", "dose", "discharge"}:
            # The plan and a reported medication list can disagree without
            # either entry recording a cause. Never assert one by inference.
            return not has(r"\b(?:symptoms?|side effects?|reaction|pain)\b", q)
    return False


def gap_description(fields):
    names = {
        "date": "the date",
        "time": "the time",
        "site": "the location",
        "laterality": "which side",
        "dose": "the dose",
        "volume": "the volume",
        "quantity": "the amount",
        "duration": "how long it lasted",
        "frequency": "how often",
        "effect": "the possible effects",
        "cause": "the reason",
        "reaction": "a recorded reaction",
        "brand": "the brand",
        "interval": "the interval",
        "size": "the size",
        "colour": "the colour",
        "bring": "what to bring",
        "admission": "the admission reading",
        "discharge": "the discharge reading",
    }
    return (
        " or ".join(dict.fromkeys(names.get(f, "that detail") for f in fields))
        or "that detail"
    )


def focused(req, rows, select):
    n = need(req)
    q = req.question
    # Comparisons, arithmetic and linked plans remain deterministic.
    if (
        req.general
        or section_request(req, n)
        or recorded_list(q)
        or strip_lookup(q)
        or has(RELATIVE, q)
        or (has(STOPPED, q) and "effect" not in n.facets)
    ):
        return None
    if not topic(q) and (
        req.compare or has(r"\b(?:trend|changed?|earlier and later|over time)\b", q)
    ):
        result = compare_rows(req, n, rows)
        if result:
            return result
    if req.compare or has(
        r"\b(?:compare|changed?|match|different|disagree|conflict|difference|versus|trend|improved?)\b",
        q,
    ):
        return None
    if (
        topic(q)
        and not n.previous
        and not set(n.facets) - {"admission", "discharge", "date"}
        and not n.own
    ):
        return None
    if "administration" in req.attributes and not n.facets:
        return None
    if has(ALLERGY, q) and "vaccine" not in n.focus:
        return None
    if (
        has(ADMIT, q)
        and not n.focus - GENERIC
        and not set(n.facets) - {"cause", "admission", "discharge"}
    ):
        return None
    if req.appointment and ("time" in n.facets or "date" in n.facets or not n.focus):
        return None
    if not n.focus and n.facets and not req.appointment and not n.own:
        return Brief(
            "Which record?",
            "Which test, medicine or event do you mean?",
            outcome="clarify",
        )
    if n.facets and n.focus == {"medicine"} and not n.own:
        return Brief(
            "Which medicine?", "Which medicine do you mean?", outcome="clarify"
        )
    if not n.facets and (not n.focus or n.focus <= GENERIC) and not n.own:
        return None
    if (
        has(HABIT, q)
        and not n.own
        and not n.facets
        and has("habit|routine|lifestyle|change", q)
    ):
        return None
    if has(r"\b(?:goal|target|booking|booked|confirmed)\b", q):
        return None
    # A dated observation cannot establish a person's present behaviour.
    if n.needs_current_quantity(q):
        rows = [s for s in rows if s.note or s.date == CASE]
        if not rows:
            return missing("a current amount")
    scope = sorted(n.focus - GENERIC or n.focus)
    subject = " ".join(scope)
    lines = []
    refs = []
    gaps = []
    for field in n.facets or [None]:
        choices = []
        candidates = search(req, n, rows, field)
        for c in candidates:
            if text := as_sentence(c.source, field, n.previous):
                choices.append((c, text))
        if not choices and n.previous and candidates:
            earlier = [
                c
                for c in candidates
                if c.source.date and c.source.date < candidates[0].source.date
            ]
            if earlier and (text := as_sentence(earlier[0].source, field)):
                choices = [(earlier[0], text)]
        if (
            len(choices) > 1
            and not any(c.source.cells for c, t in choices)
            and not req.months
            and not req.years
            and not n.previous
            and not n.own
            and not any(
                has(MEASURE, c.source.excerpt) or has(NEGATIVE, c.source.excerpt)
                for c, t in choices
            )
        ):
            if (
                len({c.source.date for c, t in choices}) > 1
                and any(
                    has(
                        r"\b(?:changed|increased|decreased|replaced)\b",
                        c.source.excerpt,
                    )
                    for c, t in choices
                )
                and not has(r"\b(?:first|last|latest|earliest|recent)\b", q)
            ):
                return None
        if not choices:
            gaps.append(field or subject)
            continue
        best, text = choices[0]
        s = best.source
        # A possible effect under a prescription is not a reported experience.
        if field == "effect" and n.focus - GENERIC - tokenize(s.excerpt):
            meds = [
                x
                for x in rows
                if x.doc == s.doc
                and x.page == s.page
                and x.start < s.start
                and has(STRENGTH, x.excerpt)
            ]
            if len(meds) != 1 or not n.focus - GENERIC <= tokenize(meds[0].excerpt):
                gaps.append(field)
                continue
            refs.append(meds[0])
        if len(n.facets) <= 1 and len(choices) > 1:
            other = next(
                (
                    (c, t)
                    for c, t in choices[1:]
                    if t != text
                    and (c.source.date == s.date or bool(c.source.note) != bool(s.note))
                    and (
                        has(NEGATIVE, c.source.excerpt) != has(NEGATIVE, s.excerpt)
                        or (
                            field in ("dose", "site", "laterality", "frequency")
                            or has(MEASURE, s.excerpt)
                            and has(MEASURE, c.source.excerpt)
                        )
                    )
                ),
                None,
            )
            if other:
                alt, second = other
                return Brief(
                    "Different entries",
                    text + " " + second,
                    [s, alt.source],
                    "comparison",
                    "The entries differ. I can’t tell which applies now. Please check with your clinician.",
                )
        if (
            not field
            and not s.cells
            and not s.note
            and not has(MEASURE + "|" + NEGATIVE + "|" + REPORTED, s.excerpt)
            and not has(r"[:;]", s.excerpt)
            and len(s.excerpt) < 155
            and not has(r"\b(?:prior|previous|latest|earliest|recent|first|last)\b", q)
            and not n.previous
            and select
        ):
            result = relevant_draft(choices, select)
            if result:
                if "screen" in tokens(q):
                    screening_plan(result, result.rows[0], rows)
                return result
        if s not in refs:
            refs.append(s)
        if field == "date" and s.date and not has(r"\d{4}", text):
            text = f"The entry is dated {day(s.date)}. " + text
        if (
            not field
            and not s.note
            and s.date
            and not req.general
            and has(r"^(?:did i (?:have|experience|report)|was there|were there)\b", q)
            and not has(
                r"\b(?:no|without|not|ever|never|now|still|currently|anymore|or)\b", q
            )
            and re.fullmatch(r"No [a-zA-Z -]+[.]?", s.excerpt)
            and not has(
                r"\b(?:or|but|except|unless|possible|change|worsening|improvement|report|history|concern|further|new|evidence)\b",
                s.excerpt,
            )
            and tokenize(s.excerpt[3:]) == n.focus
            and len(choices) == 1
        ):
            text = sentence(
                f"No. The entry on {day(s.date)} recorded {s.excerpt.lower()}"
            )
        if text not in lines:
            lines.append(text)
    if not lines:
        if n.own and subject:
            # "My notes" can refer to a clinician's notes. A specific
            # first-person request must never cross into the PDF collection.
            if (
                topic(q)
                and "measurement" in req.attributes
                and not n.facets
                and not has(
                    r"\b(?:own|personal|myself|i\s+\w+|entered|saved|added|wrote)\b", q
                )
            ):
                return None
            return missing("a matching entry in your personal notes")
        if has(HABIT, q):
            return None
        if not n.facets and not n.previous:
            if subject and any(
                has(POSSIBLE, s.section + " " + s.excerpt)
                and n.focus - GENERIC <= tokenize(s.excerpt)
                for s in rows
            ):
                return missing("confirmation that you experienced this")
            if "vaccine" in n.focus and n.focus - GENERIC:
                return missing("the requested vaccination detail")
            return None
        if "interval" in n.facets and "vision" in n.focus:
            return None
        return missing(gap_description(gaps))
    a = Brief(
        "From your notes" if all(s.note for s in refs) else "From your records",
        " ".join(lines),
        refs,
        "history" if all(s.note for s in refs) else "supported",
    )
    if not n.facets and "screen" in tokens(q) and len(refs) == 1:
        screening_plan(a, refs[0], rows)
    if gaps:
        a.outcome = "partial"
        a.limit = "I couldn’t verify " + gap_description(gaps) + "."
    return a
