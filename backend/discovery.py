"""Evidence recovery for narrative requests that a single field cannot answer."""

import re
from collections import Counter
from dataclasses import dataclass
from math import log

from .db import CASE
from .direct import Brief, topic
from .evidence import Source, has
from .grounded import as_sentence
from .measurements import hospital_boundary, period
from .passages import (
    FACETS,
    FAMILY,
    GENERIC,
    PLANNED,
    POSSIBLE,
    features,
    need,
    tokenize,
)
from .plain import render
from .retrieval import ATTRIBUTES, blocked
from .sufficiency import STRENGTH

RATIONALE = (
    r"\b(?:reason|why|indication|rationale|purpose|presenting|complaint|because)\b"
)
PROCEDURE = r"\b(?:method|technique|procedure|performed|done|how it was|what we did|examination)\b"
COURSE = r"\b(?:course|stay|progress|management|treatment|interventions?)\b"
DURATION = r"\b(?:hours?|days?|weeks?|months?|years?|overnight)\b"
REPORT = r"\b(?:history|presenting|reported|complaints?|symptoms?|reason|findings?|assessment)\b"
FRAME = set(
    "before after first second long started start happen happened hospital visit clinic appointment month day week later early time check test result find made initially get getting taken next since until began begin given followup deal treated help went".split()
)


@dataclass(frozen=True)
class Candidate:
    source: Source
    score: float
    hits: frozenset
    role: bool


def purpose(req):
    q = req.question
    if has(r"\b(?:why|reason|purpose|indication|what .+ for\??$)", q):
        return RATIONALE
    if (
        has(
            r"\b(?:method|procedure|how (?:did|was)|done|performed|what .{0,40}did|what happened)\b",
            q,
        )
        and has(r"exam|appointment|procedure|screen|check|test", q)
        and (
            req.appointment
            or has(
                r"method|procedure|perform|done|how (?:did|was)|technique|equipment|used?",
                q,
            )
        )
        and not has(
            r"book|next|due|repeat|when|result|findings?|show|reveal|noted|report|suggest|impression|diagnos|blood pressure|reading|compare",
            q,
        )
    ):
        return PROCEDURE
    if (
        not req.compare
        and not hospital_boundary(q)
        and not topic(q)
        and not has(
            r"medicin|prescri|drug|pill|dose|diagnos|allerg|before and after|after (?:my |the )?discharge",
            q,
        )
        and has(r"\b(?:hospital|inpatient|admitted|stay)\b", q)
        and has(r"\b(?:during|while|course|treat\w*|then|how|after)\b", q)
    ):
        return COURSE
    if hospital_boundary(q):
        return ""
    if has("how long|symptom|complaint|before|after", q):
        return REPORT
    return ""


def eligible(req, n, rows):
    inside = period(req, rows)
    course = purpose(req) == COURSE
    for s in rows:
        same_stay = (
            not req.months
            and not req.years
            and course
            and has("hospital|inpatient", s.title)
            and has(COURSE, s.section)
            and not has(
                r"after (?:my )?(?:discharge|hospital stay)|before (?:my )?admission",
                req.question,
            )
        )
        if (
            s.is_heading
            or s.kind == "leaflet"
            or (s.date and (s.date > CASE or (not same_stay and not inside(s.date))))
        ):
            continue
        if n.own and not s.note:
            continue
        context = s.section + " " + s.excerpt
        if blocked(context) or len(s.excerpt) > 245 or not s.excerpt.strip():
            continue
        if has(FAMILY, context + " " + s.title) != has(FAMILY, req.question):
            continue
        if has(POSSIBLE, context) and not has(POSSIBLE, req.question):
            continue
        if has(STRENGTH, s.excerpt) or has(
            r"^\s*(?:patient|DOB|name|address|ID)\s*:", s.excerpt
        ):
            continue
        if has(r"\b(?:left|right)\b", req.question) and not has(
            "left or right|right or left", req.question
        ):
            if any(
                has(r"\b" + side + r"\b", req.question)
                and not has(r"\b" + side + r"\b", context)
                for side in ("left", "right")
            ):
                continue
        yield s


def retrieve(req, rows):
    """Soft rank scoped clauses, retaining multiple purposes in the same event."""
    q = req.question
    n = need(req)
    role = purpose(req)
    focus = n.focus - FRAME
    parts = [
        tokenize(p) & focus
        for p in re.split(r"\s+(?:and|then|also|but)\s+|[?,;]", q, flags=re.I)
    ]
    parts = [p for p in parts if p - GENERIC]
    specific = focus - GENERIC
    available = list(eligible(req, n, rows))
    freq = Counter(w for s in available for w in features(s.excerpt) & specific)
    ranked = []
    for s in available:
        body = features(s.excerpt)
        event = features(s.title + " " + s.section)
        hits = body & specific
        aligned = bool(role and has(role, s.section))
        if not hits and not (aligned and focus & event):
            continue
        if n.focus & GENERIC and not n.focus & GENERIC & (event | body):
            continue
        if (
            has(PLANNED, s.excerpt)
            and not n.future
            and not (aligned and role == RATIONALE)
        ):
            continue
        if s.cells and not as_sentence(s):
            continue
        if not s.cells and not s.note and len(s.excerpt.split()) < 2:
            continue
        if any(
            has(pattern, q) and not has(pattern, s.excerpt) for pattern in ATTRIBUTES
        ):
            continue
        if role == RATIONALE and not (
            aligned or has(r"\b(?:because|reason|due to|indication)\b", s.excerpt)
        ):
            continue
        if role == PROCEDURE and (
            has(RATIONALE, s.section) or not aligned and not has(PROCEDURE, s.excerpt)
        ):
            continue
        if role == COURSE and not aligned:
            continue
        if not role and not hits:
            continue
        if not role and not (specific <= body | event or len(hits) >= 2):
            continue
        if (
            not role
            and len(specific) == 1
            and len(focus) == 1
            and not s.note
            and not has(REPORT, s.section)
        ):
            continue
        if not aligned and not s.note and len(hits) == 1 and len(specific) > 2:
            continue
        if not (role == RATIONALE and aligned) and any(
            not has(FACETS[f], s.excerpt)
            for f in n.facets
            if f not in ("duration", "cause")
        ):
            continue
        score = sum(1 + log((len(available) + 1) / (freq[t] + 1)) for t in hits)
        score += (
            3 * len(event & focus) + 6 * aligned + sum(2 for p in parts if p & hits)
        )
        if "duration" in n.facets:
            # A duration on a different complaint cannot complete a
            # qualified symptom (e.g. shoulder pain versus knee pain).
            symptom = {"pain", "swelling", "rash"}
            if (
                hits & symptom
                and specific - symptom
                and not (specific - symptom) & (body | event)
            ):
                continue
        if "duration" in n.facets and has(DURATION, s.excerpt):
            score += 5
        ranked.append(Candidate(s, score, hits, aligned))
    if "duration" in n.facets:
        ranked = [c for c in ranked if not any(c.hits < other.hits for other in ranked)]
    return sorted(ranked, key=lambda c: -c.score)


def shortlist(req, ranked):
    """Limit prompt size without cutting an individual statement or its negation."""
    if not ranked:
        return []
    n = need(req)
    anchor = ranked[0]
    scope = anchor.source
    peers = [
        c
        for c in ranked
        if c.source.doc == scope.doc
        and c.source.page == scope.page
        and c.source.note == scope.note
    ]
    parts = [
        tokenize(p) & (n.focus - FRAME - GENERIC)
        for p in re.split(r"\band\b|[?;,]", req.question, flags=re.I)
    ]
    choices = [anchor]
    for part in parts:
        match = next(
            (c for c in peers if part & c.hits and not c.hits <= anchor.hits), None
        )
        if match and match not in choices:
            choices.append(match)
    for c in peers + ranked:
        if c not in choices and len(choices) < 6:
            choices.append(c)
    return choices[:6]


def narrative(req, rows, infer):
    q = req.question
    n = need(req)
    role = purpose(req)
    if (
        req.decision
        or req.general
        or n.previous
        or n.needs_current_quantity(q)
        or req.compare
        or topic(q)
    ):
        return None
    if has(
        r"\b(?:should|diagnos\w*|safe|risk|dose|prescrib\w*|medicine|stop|target|goal|brand|confirmed|booking|booked|tomorrow)\b",
        q,
    ):
        return None
    if set(n.facets) - {"duration", "cause"}:
        return None
    if not role and not has(r"\b(?:and|but|what|how|tell|describe|explain)\b", q):
        return None
    # A question about a reminder or saved list can end in "for" without
    # requesting the clinical rationale in an unrelated document.
    if (
        not n.own
        and any(s.note for s in rows)
        and has(r"\b(?:notes?|reminders?|my own|my list|my history|saved|wrote)\b", q)
    ):
        return None
    ranked = retrieve(req, rows)
    choices = shortlist(req, ranked)
    if not choices:
        return None
    top = choices[0]
    s = top.source
    # A rationale is often a short paragraph, with the qualification or
    # second reason in the immediately following sentence.
    if role == RATIONALE and top.role and s.section:
        group = [
            z
            for z in eligible(req, n, rows)
            if z.doc == s.doc
            and z.page == s.page
            and z.section == s.section
            and not z.cells
            and not z.note
        ]
        if 1 < len(group) <= 3 and sum(len(z.excerpt) for z in group) <= 320:
            for z in group:
                if all(c.source != z for c in choices):
                    choices.insert(1, Candidate(z, top.score - 1, frozenset(), True))
    if role == PROCEDURE and not (
        top.role and (features(s.title) | features(s.section)) & n.focus
    ):
        return None
    if role in (COURSE, REPORT) and not top.hits:
        return None
    if role == RATIONALE and not top.hits and not (n.focus & features(s.title)):
        return None
    budget = 1450
    candidates = {}
    items = {}
    for c in choices:
        z = c.source
        rec = " · ".join(filter(None, [z.date, z.title, z.context, z.excerpt]))
        if len(rec.encode()) > budget:
            continue
        k = str(len(items))
        items[k] = rec
        candidates[k] = z
        budget -= len(rec.encode()) + 10
    if not items or top.source not in candidates.values():
        return None
    result = infer(items)
    if (
        result.intent not in ("find", "compare")
        or not result.ids
        or any(k not in candidates for k in result.ids)
    ):
        return None
    selected = [candidates[k] for k in result.ids if k in candidates]
    # Validate the choice independently. A paraphrase can cause the selector
    # to miss the strongest direct evidence. Keep the best literal match in
    # that case and recover any distinct clause that the selection omitted.
    near = [
        c
        for c in choices
        if c.source in selected
        and c.score >= top.score - 2
        and c.hits >= top.hits
        and c.role == top.role
    ]
    if not near and top.source not in selected:
        # A different topic is never a valid fallback. A selected companion
        # can only supply context when the same event and role are verified.
        if not top.role or not any(
            c.source in selected
            and c.role
            and c.source.doc == s.doc
            and c.source.section == s.section
            for c in choices
        ):
            return None
    anchor = min(near, key=lambda c: selected.index(c.source)) if near else top
    s = anchor.source
    accepted = [s]
    peers = [
        c
        for c in choices
        if c.source.doc == s.doc
        and c.source.page == s.page
        and c.source.note == s.note
        and c.source in candidates.values()
    ]
    covered = set(anchor.hits)
    if role == RATIONALE and anchor.role:
        accepted.extend(
            c.source
            for c in peers
            if c.source != s
            and c.source.section == s.section
            and abs(c.source.start - s.start) <= 200
        )
    elif has(r"\band\b|[?;].+\w", q):
        for c in peers:
            if not c.hits - covered:
                continue
            if c.source not in selected and not (
                c.role and c.source.section == s.section
            ):
                continue
            if role == COURSE and c.source.section != s.section:
                continue
            if len(accepted) >= 2:
                break
            accepted.append(c.source)
            covered.update(c.hits)
    accepted = sorted(accepted, key=lambda z: z.start)[:3]
    if any(not as_sentence(z) for z in accepted):
        return None
    texts = [
        as_sentence(z) if z.note or z.cells else z.excerpt.strip() for z in accepted
    ]
    if sum(map(len, texts)) > 400:
        return None
    lead = (
        " ".join(texts)
        if any(z.note or z.cells for z in accepted)
        else render(
            req, accepted, rationale=role == RATIONALE, procedure=role == PROCEDURE
        )
    )
    response = Brief(
        "From your notes" if s.note else "From your records",
        lead,
        accepted,
        "history" if s.note else "supported",
    )
    if has(r"\band\b", q) and role != RATIONALE:
        clauses = [
            tokenize(x) & (n.focus - FRAME - GENERIC)
            for x in re.split(r"\band\b", q, flags=re.I)
        ]
        if any(
            part and not part & (covered | features(s.title + " " + s.section))
            for part in clauses
        ):
            response.outcome = "partial"
            response.limit = "I could verify only this part of your question."
    if "duration" in n.facets and not has(DURATION, lead):
        response.outcome = "partial"
        response.limit = "I couldn’t verify how long it lasted."
    return response
