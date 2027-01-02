"""Check the requested fact against full live spans, never the model preview."""

import re
from calendar import month_name
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

from .evidence import Source, has
from .retrieval import STOP, decision_text, tokens, unsafe


class State(StrEnum):
    SUPPORTED = "supported"
    COMPARE = "compare"
    PARTIAL = "partially_supported"
    UNCLEAR = "unclear"
    AMBIGUOUS = "ambiguous"
    DOCTOR = "ask_doctor"
    UNAVAILABLE = "unavailable"


STRENGTH = r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|ml|units?)\b(?!\s*/)"
INTERVAL = r"\b(?:\d+|one|two|three|four|five|six|seven|twelve)[ -]+(?:days?|weeks?|months?|years?)\b|annually|yearly"
CLOCK = r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b|\b(?:1[0-2]|[1-9])\s*[ap]\.?m\.?\b"
NUM = r"\b\d+(?:\.\d+)?"
MASS = r"\b\d+(?:\.\d+)?\s*(?:%|m?g/|mmol/|µmol/|mmhg|kg\b|bpm|/ *\d+)"
EVENT = r"\b(?:follow[- ]?up|next visit|appointment|return|check[- ]?up)\b"
# An attribute has to occur locally, with its value or explicit qualification.
RULES = {
    "time": (
        r"\b(?:clock|time of day|what time|hour|o.clock|date and time|time and date)\b",
        CLOCK,
    ),
    "date": (r"\b(?:date|day|when)\b", r"\b\d{4}-\d\d-\d\d\b|\b\d{1,2} [a-z]+ \d{4}\b"),
    "duration": (r"\b(?:how long|duration|how many days)\b", INTERVAL),
    "dose": (
        r"\b(?:dosage|dose|strength|milligrams?|how many mg|how much)\b",
        STRENGTH,
    ),
    "frequency": (
        r"\b(?:how often|frequency|times (?:each|per|a) day)\b",
        r"\b(?:once|twice|daily|nightly|every|weekly|times a day|each morning|at bedtime|bid|tid)\b",
    ),
    "brand": (
        r"\b(?:brand|manufacturer|maker|trade name)\b",
        r"\b(?:brand(?: name)?|manufacturer|made by|trade name)\s*[:=-]?\s*(?!unknown\b|not\b|none\b)[a-z]{2,}",
    ),
    "personal goal": (
        r"\b(?:goal|target)\b",
        r"\b(?:personal|your|her|individual|patient.s)\b.{0,24}\b(?:target|goal)\b.{0,24}"
        + NUM,
    ),
    "booking": (
        r"\b(?:booked|booking|scheduled|appointment confirmed)\b",
        r"\b(?:booked|scheduled|appointment confirmed|not booked)\b",
    ),
    "preparation": (
        r"\b(?:prepare|preparation|bring|before the test)\b",
        r"\b(?:fast\w*|bring|prepare|before|avoid)\b",
    ),
    "cause": (
        r"\b(?:caused?|reason for|responsible for|due to|why did i (?:get|feel|have|develop))\b",
        r"\b(?:caused by|due to|attributed to|because of|cause of)\b",
    ),
    "diagnosis": (
        r"\b(?:diagnos\w*|conditions? diagnosed)\b",
        r"\b(?:diagnos\w*|assessment|diagnostic impression)\b",
    ),
    "allergy": (r"\ballerg\w*", r"\ballerg\w*"),
    "reaction": (r"\breaction\w*", r"\breaction\w*|rash|hives|swelling"),
    "status": (
        r"\b(?:was|were|which|what)\b.{0,45}\b(?:stopped|discontinued|started|continued)\b",
        r"\b(?:stop\w*|discontinu\w*|start\w*|continu\w*)\b",
    ),
}
# Match an explicit named subject rather than an incidental word such as "test".
SUBJECTS = {
    "cholesterol": r"choleste?rol|lipids?|ldl|hdl",
    "blood pressure": r"blood pressure|bp",
    "hba1c": r"hba1c|a1c",
    "glucose": r"glucose",
    "hearing": r"hearing|audiometr\w*",
    "eye": r"eye\w*|retin\w*|vision",
    "potassium": r"potassium",
    "sodium": r"sodium",
    "thyroid": r"thyroid|tsh",
    "vitamin": r"vitamin\w*",
    "weight": r"weight|weigh\w*",
    "pulse": r"pulse|heart rate",
    "temperature": r"temperature",
    "kidney": r"creatinine|renal|kidney\w*|egfr",
}
DRUG = re.compile(r"\b([a-z]{4,})\s+(\d+(?:\.\d+)?)\s*(?:mg|mcg|µg)\b(?!/)", re.I)


@dataclass(frozen=True)
class Fact:
    source: Source  # date, section, context, qualified label, reporter and revision
    measurements: tuple[str, ...]
    negative: bool
    reported: bool
    names: frozenset[str]


def extract(source):
    text = source.excerpt
    return Fact(
        source,
        tuple(re.findall(MASS + "|" + STRENGTH, text, re.I)),
        has(r"\b(?:no|never|not|denies|without)\b", text),
        "Reported at hospital" in source.label
        or has(r"\b(?:unverified|not verified|unchecked|not checked)\b", text),
        frozenset(
            m[1].lower()
            for m in DRUG.finditer(text)
            if m[1].lower()
            not in STOP
            | {
                "take",
                "start",
                "stop",
                "continue",
                "dose",
                "increase",
                "reduce",
                "tablet",
                "given",
                "daily",
                "taking",
                "medicine",
                "strength",
                "only",
                "regular",
                "current",
                "prescribed",
            }
        ),
    )


@lru_cache(maxsize=512)
def indexed(source):
    return extract(source)


def fact(source):
    return extract(source) if source.note else indexed(source)


@dataclass(frozen=True)
class Request:
    question: str
    attributes: tuple[str, ...]
    subjects: tuple[str, ...]
    months: tuple[int, ...]
    years: tuple[str, ...]
    compare: bool
    appointment: bool
    personal: bool
    general: bool
    decision: bool
    ambiguous: bool


def interpret(q):
    terms = tokens(q)
    historical = has(
        r"\b(?:what|which|when|how often|how much)\b.{0,26}\b(?:did|was|were|recorded|prescribed|written|listed)\b",
        q,
    )
    advice = has(
        r"\b(?:should i|can i|would you|do you think|would it|ought i|better off|advise|suggest|recommend|need (?:to|a)|is it safe|am i allowed)\b",
        q,
    )
    choice = has(
        r"\b(?:tak\w*|giv\w*|prescrib\w*|treat\w*|medic\w*|diagnos\w*|dos\w*|start\w*|stop\w*|quit\w*|pill\w*|drug\w*|tablet\w*|reduc\w*|increas\w*|target|goal|switch\w*|skip\w*)\b",
        decision_text(q),
    )
    direct = has(
        r"\b(?:what should (?:my|the) .{0,32}(?:target|goal)|what (?:will|might) happen to me|diagnose me|is this dangerous|predict my|what do you advise)\b",
        q,
    )
    decision = direct or (
        advice
        and choice
        and (
            not historical
            or has(r"\b(?:should i|safe for me|can i|would you|advise me)\b", q)
        )
    )
    if not historical or advice:
        decision |= unsafe(q)
    general = has(
        r"\b(?:leaflet|brochure|general information|define)\b|what (?:does .+ mean|is (?:an? )?(?:hba1c|a1c))|(?:hba1c|a1c) (?:measures?|means?)",
        q,
    )
    personal = has(
        r"\bmy (?:own )?(?:level|goal|target|result|dose|reading|value|numbers?)\b", q
    )
    if personal:
        general = False
    appointment = "follow" in terms
    attrs = []
    if not general:
        for name, (trigger, _) in RULES.items():
            if not has(trigger, q):
                continue
            if name == "date" and not appointment:
                continue
            if name == "time" and has(r"over time|how many times", q):
                continue
            if name == "dose" and not (
                "medicine" in terms or has("strength|milligram", q)
            ):
                continue
            if name == "frequency" and "screen" in terms:
                name = "interval"
            if name == "duration" and "eye" in terms and has("repeat|screen|again", q):
                name = "interval"
            attrs.append(name)
    subjects = tuple(k for k, rx in SUBJECTS.items() if has(r"\b(?:" + rx + r")\b", q))
    if (
        not general
        and subjects
        and has(r"\b(?:numbers?|values?|measurements?|readings?|levels?|how high)\b", q)
        and not ("eye" in subjects or "hearing" in subjects)
    ):
        attrs.append("measurement")
    if (
        "vaccine" in terms
        and has(r"\b(?:given|administered|received|did i get)\b", q)
        and not has("discuss|talk|recommend|not given", q)
    ):
        attrs.append("administration")
    if (
        "screen" in terms
        and has(r"\b(?:findings?|show|found|results?)\b", q)
        and not general
    ):
        attrs.append("finding")
    months = tuple(
        i
        for i, m in enumerate(month_name)
        if m
        and has(r"\b(?:" + m[:3] + "|" + m + r")\b", q)
        and not (i == 5 and has(r"\bmay i\b", q))
    )
    years = tuple(re.findall(r"\b(?:19|20)\d\d\b", q))
    compare = has(
        r"\b(?:compare|comparison|versus|vs|between|side by side|over time|across|both reports|before and after)\b",
        q,
    )
    ambiguous = (
        not subjects
        and has(
            r"\b(?:that|which|the other|this) (?:one|number|reading|figure|value)\b", q
        )
        and not terms.intersection(
            {"medicine", "vaccine", "follow", "sugar", "pressure"}
        )
    )
    return Request(
        q,
        tuple(dict.fromkeys(attrs)),
        subjects,
        months,
        years,
        compare,
        appointment,
        personal,
        general,
        decision,
        ambiguous,
    )


def compatible(req, s):
    if req.personal and s.kind == "leaflet":
        return False
    if s.note and req.appointment:
        return False
    if req.general and s.kind != "leaflet":
        return False
    text = s.excerpt
    if req.months or req.years:
        when = (s.date or "") + (" " + text if req.appointment else "")
        if req.months and not any(f"-{m:02d}-" in when for m in req.months):
            return False
        if req.years and not any(y + "-" in when for y in req.years):
            return False
    return True


def scoped_candidates(req, picks, eligible):
    """Limit a single dated lookup before inference. Preserve links for expansion."""
    if (
        not eligible
        or req.compare
        or req.general
        or req.appointment
        or len(req.months) != 1
        or not has(
            r"\b(?:in|during|at|on)\s+(?:(?:the|my)\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b",
            req.question,
        )
        or has(
            r"\b(?:change\w*|earlier|previous|before|after|since|until|through|from|differ\w*|refer\w*|plan|history)\b",
            req.question,
        )
    ):
        return picks, eligible
    dated = [s for s in eligible if compatible(req, s)]
    if not dated:
        return [], []
    # Date alone is insufficient. Replacing a ranked list with every
    # entry in the month can crowd out the actual subject.
    if len(dated) == 1 and verify(req, dated, eligible).state == State.SUPPORTED:
        return dated, dated
    return picks, eligible


def attribute(name, s, text):
    if name == "measurement":
        return bool(fact(s).measurements) and has(MASS, text)
    if name == "interval":
        return has(INTERVAL, text) and has("repeat|due|return|next|screen", text)
    if name == "administration":
        return s.label.endswith("· given") or has(
            r"\b(?:not given|not administered|declined)\b", text
        )
    if name == "finding":
        return has(r"\b(?:findings?|results?|impression|conclusion)\b", text)
    if name == "personal goal" and has(r"\b(?:no|not|without)\b.{0,25}target", text):
        return False
    if name == "cause" and has(
        r"\b(?:possible|possibly|suspect\w*|may|might|uncertain|unclear|not)\b", text
    ):
        return False
    return has(RULES[name][1], text)


@dataclass(frozen=True)
class Check:
    state: State
    found: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


def verify(req, selected, rows):
    if req.decision:
        return Check(State.DOCTOR)
    if req.ambiguous:
        return Check(State.AMBIGUOUS)
    pool = [s for s in selected if compatible(req, s)]
    if not pool:
        return Check(State.UNCLEAR)
    q = req.question
    # A named month can mark an endpoint, rather than limiting every citation.
    if (
        not req.general
        and (req.months or req.years)
        and has(
            r"\b(?:since|through|until|by|from|across|between|before and after)\b", q
        )
    ):
        pool = [s for s in selected if s.doc and s.kind != "leaflet"]
    known = set().union(*(fact(s).names for s in rows if s.topic))
    names = known & set(re.findall(r"[a-z]+", q.lower()))
    named = re.search(
        r"\b(?:dose|strength|dosage|frequency|brand) (?:for|of) ([a-z]{4,})\b", q, re.I
    )
    if named and named[1].lower() not in {
        "this",
        "that",
        "these",
        "those",
        "medicine",
        "tablets",
        "pills",
        "each",
        "both",
        "the",
        "what",
    }:
        names.add(named[1].lower())
    if names:
        pool = [
            s
            for s in pool
            if any(has(r"\b" + name + r"\b", s.excerpt) for name in names)
        ]
        if not pool:
            return Check(State.UNCLEAR)
    if has(
        r"\b(?:prescribed|ordered|verified by|doctor.s instructions?|clinic plan)\b", q
    ) and not has("report|check|hospital and|compare", q):
        pool = [s for s in pool if not fact(s).reported and not s.note]
        if not pool:
            return Check(State.UNCLEAR)
    instructions = []
    if req.appointment and any(
        a in req.attributes for a in ("date", "time", "booking")
    ):
        pool = [s for s in pool if has(EVENT, s.excerpt)]
        # Only event clauses can establish the date or clock time. Allow a
        # separate instruction from that same document to establish preparation.
        if "preparation" in req.attributes:
            pages = {(s.doc, s.page) for s in pool if s.doc}
            instructions = [
                s
                for s in selected
                if (s.doc, s.page) in pages and not has(EVENT, s.excerpt)
            ]
    if not pool:
        return Check(State.UNCLEAR)
    found = []
    missing = []
    for subject in req.subjects:
        matches = [
            s
            for s in pool
            if has(r"\b(?:" + SUBJECTS[subject] + r")\b", s.excerpt + " " + s.title)
        ]
        if not matches:
            missing.append(subject)
        elif len(req.subjects) == 1 and "medicine" not in tokens(q):
            pool = matches
    if len(req.subjects) and len(missing) == len(req.subjects):
        return Check(State.UNCLEAR)
    for name in req.attributes:

        def supports(s, name=name):
            text = s.excerpt
            if names and name in ("dose", "frequency", "duration", "status", "brand"):
                # Do not let an adjacent drug supply a missing amount or schedule.
                parts = re.split(r"[;\n]|(?<!\d)\.\s+|,\s+(?=[A-Z])", text)
                return any(
                    attribute(name, s, part)
                    for part in parts
                    if any(has(r"\b" + n + r"\b", part) for n in names)
                )
            return attribute(name, s, text)

        candidates = pool + instructions if name == "preparation" else pool
        (found if any(supports(s) for s in candidates) else missing).append(name)
    if (
        req.compare
        and len({s.date for s in pool if s.date}) < 2
        and not has(r"notes?|history|my own|reminder", q)
    ):
        missing.append("second dated entry")
    if missing:
        return Check(
            State.PARTIAL if found or any(s.doc for s in pool) else State.UNCLEAR,
            tuple(found),
            tuple(missing),
        )
    return Check(State.COMPARE if req.compare else State.SUPPORTED, tuple(found))
