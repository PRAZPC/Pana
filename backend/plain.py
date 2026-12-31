"""Compose from verified spans. Wording changes here never alter source text."""

import re
from datetime import date

from .db import CASE
from .direct import Brief
from .evidence import has
from .grounded import focused, gap_description, sentence
from .measurements import day, period
from .passages import FAMILY, GENERIC, POSSIBLE, REPORTED, need, tokenize
from .retrieval import blocked
from .sufficiency import interpret

EXACT = r"\b(?:verbatim|quote|exact (?:wording|words|text)|word for word)\b"


def lower_initial(text):
    return text if text[:2].isupper() else text[:1].lower() + text[1:]


def personal(text):
    """Convert the patient as grammatical subject, without changing other people."""
    if has(FAMILY + r"|\b(?:they|staff|partner|friend|carer|caregiver)\b", text):
        return text
    text = re.sub(r"^(?:the patient|she|he) was\b", "You were", text, flags=re.I)
    text = re.sub(r"^(?:the patient|she|he) has\b", "You have", text, flags=re.I)
    text = re.sub(r"^(?:the patient|she|he) is\b", "You are", text, flags=re.I)
    text = re.sub(
        r"^(?:the patient|she|he) (?=had|did|needed|reported|felt|was|could|took|said|went|denied|received|noticed|described|used|wore|stopped|started|returned)",
        "You ",
        text,
        flags=re.I,
    )
    return re.sub(r"^(?:her|his) ", "Your ", text, flags=re.I)


def method(text, question):
    """Render a list of procedures. Exclude an explicitly set-aside modality."""
    items = re.split(r",\s*(?:and\s+)?", text.strip(" ."), flags=re.I)
    if len(items) < 2 or has(
        r"\b(?:not|no|except|possible|planned|declined|or|if|unable)\b", text
    ):
        return ""
    exclude = re.search(
        r"\b(?:apart from|besides|other than|except for)\s+([^,?]+)", question, re.I
    )
    actions = []
    for item in items:
        if (
            exclude
            and has(r"photo|picture|image", exclude[1])
            and has(r"photo|picture|image", item)
        ):
            continue
        m = re.fullmatch(r"(?:a |an )?(.+?) (test|check|measurement)", item, re.I)
        if not m:
            return ""
        action = {"test": "tested", "check": "checked", "measurement": "measured"}[
            m[2].lower()
        ]
        actions.append(action + " your " + lower_initial(m[1]))
    if actions:
        return sentence("They " + " and ".join(actions))
    return ""


def render(req, accepted, *, rationale=False, procedure=False):
    q = req.question
    source = accepted[0]
    lines = [s.excerpt.strip(" .") for s in accepted]
    if has(EXACT, q):
        return " ".join(f"“{s.excerpt}”" for s in accepted)
    if procedure and len(lines) == 1:
        if actions := method(lines[0], q):
            return actions
        if not has(r"\b(?:was|were|had|did|used|performed|not|no)\b", lines[0]):
            return sentence("The procedure included " + lower_initial(lines[0]))
    if rationale:
        intro = f"On {day(source.date)}, the clinic" if source.date else "The record"
        if not has(r"clinic|vaccin|immuni[sz]", source.title):
            intro = f"The {source.title.lower()}" + (
                " from " + day(source.date) if source.date else ""
            )
        return sentence(
            intro + " explained that " + lower_initial(personal(lines[0]))
        ) + "".join(" " + sentence(personal(t)) for t in lines[1:])
    result = []
    for t in lines:
        length = re.fullmatch(
            r"(.+?) (?:for|lasted) ((?:about |around |nearly |over |at least |less than )?(?:\d+(?:\.\d+)?|[a-z]+) (?:minutes?|hours?|days?|weeks?|months?|years?))",
            t,
            re.I,
        )
        if (
            length
            and has("how long|duration|how many", q)
            and not has(
                r"\b(?:no|not|denied|possible|reported|may|will|advised|taking|prescribed|was|were|has|have|she|he|patient|since|started)\b",
                length[1],
            )
        ):
            symptoms = lower_initial(length[1])
            adjectives = {
                "tiredness": "tired",
                "fatigue": "tired",
                "dizziness": "dizzy",
                "nausea": "nauseous",
                "breathlessness": "short of breath",
                "weakness": "weak",
                "thirst": "thirsty",
            }
            # Only transform coordinated nouns when every qualifier survives.
            feelings = []
            for part in symptoms.lower().split(" and "):
                name = part.removeprefix("increased ")
                if name not in adjectives:
                    break
                word = adjectives[name]
                feelings.append(word if part == name else f"more {word} than usual")
            else:
                result.append(
                    sentence(f"For {length[2]}, you felt " + " and ".join(feelings))
                )
                continue
            result.append(sentence(f"For {length[2]}, you had {symptoms}"))
            continue
        t = personal(t)
        # Keep the scope and timing of a finding, even for two adjacent clauses.
        if (
            len(lines) > 1
            and t.split()[0].lower() == lines[0].split()[0].lower()
            and result
            and has(r"\b(?:is|was)\b", t)
        ):
            t = re.sub(r"^(\w+) is\b", r"The \1 was", lower_initial(t), flags=re.I)
            t = re.sub(r"^(\w+) was\b", r"The \1 was", lower_initial(t), flags=re.I)
            t = re.sub(r"\bgoes (up|down)\b", r"went \1", t, flags=re.I)
        if has(
            r"^(?:swelling|pain|numbness|redness|itching) (?:in|of|around|over) ", t
        ):
            t = "You had " + lower_initial(t)
        result.append(sentence(t))
    return " ".join(result)


# Return-to-activity instructions can give a condition, a date, or both.
ACTIVITY = r"\b(?:return(?:ing)? to|(?:go|going|get|getting) back to|resum(?:e|ing)|restart(?:ing)?)\s+(?:my |the )?([a-z]+(?:[ -][a-z]+)?)"
TIME = r"\b(?:when|what date|which date|date|what day|how soon|how long|specific day)\b"
CONDITION = r"\b(?:when|once|as soon as|as tolerated|as able|if|until|after|provided|unless|within)\b"
CALENDAR = r"\b(?:\d{4}-\d\d-\d\d|\d{1,2}(?:st|nd|rd|th)? (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*(?: \d{4})?)\b"


def usable(s):
    return (
        not s.is_heading
        and (not s.date or s.date <= CASE)
        and not blocked(s.excerpt + " " + s.section)
        and not has(FAMILY, s.excerpt + " " + s.section)
    )


def body(s):
    return s.excerpt.lstrip("•-– \x7f").strip()


def conditional(req, rows):
    q = req.question
    if req.general or not has(TIME, q) or not (target := re.search(ACTIVITY, q, re.I)):
        return None
    if has(r"medicine|dose|tablet|prescri|drug|medication|treatment", q):
        return None
    aliases = {"job": "work", "schooling": "school"}

    def activity_name(match):
        word = match[1].lower().split()[0]
        return aliases.get(word, word)

    activity = activity_name(target)
    inside = period(req, rows)
    candidates = []
    for s in rows:
        if s.kind != "document" or not s.date or not inside(s.date) or not usable(s):
            continue
        if has(r"hospital|discharg", q) and not has(r"hospital|discharg", s.title):
            continue
        if has(r"\bclinic\b", q) and has(r"hospital|discharg", s.title):
            continue
        text = body(s)
        match = re.search(ACTIVITY, text, re.I)
        if not match or activity_name(match) != activity:
            continue
        if not has(
            r"advice|discharg|instructions?|plan|recommend|return|activity",
            s.section + " " + s.title,
        ) or has(REPORTED + "|" + POSSIBLE, text):
            continue
        # Never detach a prohibition or exception from the action.
        clause = text
        lead_in = text[: match.start()]
        if lead_in.rstrip().endswith((",", ";", " and")) and not has(
            r"no\b|not|don['’]t|never|if|until|only|after|unless|when|\d|before|avoid|may|could|must|should|without|provided|once|do not|rather|then|delay",
            lead_in,
        ):
            clause = text[match.start() :]
        if len(clause) > 240 or not has(CONDITION + "|" + CALENDAR, clause):
            continue
        candidates.append((s, clause))
    if not candidates:
        return None
    if len(candidates) > 1:
        if len(candidates) > 3:
            return Brief("Which visit?", "Which visit do you mean?", outcome="clarify")
        return Brief(
            "Recorded instructions",
            " ".join(
                f"On {day(s.date)} the instruction was “{t}”" for s, t in candidates
            ),
            [s for s, t in candidates],
            "comparison",
        )
    s, clause = candidates[0]
    origin = (
        "discharge instructions"
        if has("hospital|discharg", s.title)
        else "instructions"
    )
    subject = f"Your {origin} from {day(s.date)}"
    clause = re.sub(
        CALENDAR,
        lambda m: (
            day(m[0])
            if re.fullmatch(r"\d{4}-\d\d-\d\d", m[0]) and valid_date(m[0])
            else m[0]
        ),
        clause,
    )
    specific = has(CALENDAR, clause)
    if has(r"^(return|resume|restart)\b", clause):
        answer = sentence(f"{subject} said to {lower_initial(clause)}")
    else:
        answer = sentence(f"{subject} said: {clause}")
    gap = not specific and has(r"\bdate\b|specific day|exact day", q)
    if gap:
        answer = "There’s no specific date in that instruction. " + answer
    return Brief("When to return", answer, [s], "partial" if gap else "supported")


def valid_date(text):
    try:
        date.fromisoformat(text)
        return True
    except ValueError:
        return False


EDUCATION = r"\b(?:leaflet|brochure|handout|pamphlet)\b"
ADHERENCE = r"\b(?:follow(?:ed|ing)?|adher\w*|actually|did i|put .+ into practice|stuck to|compli\w*|did (?:it|that)|my (?:own )?(?:notes?|history)|clinic notes?)\b"
BEHAVIOUR = r"\b(?:i|you|she|he|patient|reports?|reported|started|switched|stopped|chose|chooses|used|eats?|ate|drinks?|drank|takes?|took|followed)\b"


def advice(req, rows):
    """An educational source and evidence of a person's actions are different claims."""
    q = req.question
    if not has(EDUCATION, q) or not has(ADHERENCE, q):
        return None
    clauses = re.split(
        r"(?:[,;?]|\b(?:and|but|also)\b)\s*(?=(?:what|which|does|do|did|have|has|is|was|according|can)\b)",
        q,
        flags=re.I,
    )
    query = next((v for v in clauses if has(EDUCATION, v)), q)
    focus = tokenize(query) - set(
        "leaflet brochure handout pamphlet versus vs instead rather than follow followed recommend advise advice suggest suggests".split()
    )
    if not focus:
        return None
    ranked = []
    for s in rows:
        if s.kind != "leaflet" or not usable(s):
            continue
        hits = focus & tokenize(body(s))
        if hits and len(hits) >= min(2, len(focus)):
            ranked.append((len(hits), s, hits))
    if not ranked:
        return None
    ranked.sort(key=lambda x: -x[0])
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        return Brief(
            "Which advice?",
            "Which recommendation in the leaflet do you mean?",
            outcome="clarify",
        )
    _, guide, hits = ranked[0]
    text = body(guide)
    if len(text) > 210:
        return None
    when = " from " + day(guide.date) if guide.date else ""
    if has(
        r"^(choose|prefer|carry|use|keep|bring|drink|eat|limit|avoid|take|try|wear|walk|record|pick|replace)\b",
        text,
    ):
        lead = sentence("The leaflet" + when + " suggests you " + lower_initial(text))
    else:
        lead = sentence("The leaflet" + when + " says: " + text)
    clinical = []
    personal_notes = []
    inside = period(req, rows)
    for s in rows:
        if s.kind == "leaflet" or not usable(s) or (s.date and not inside(s.date)):
            continue
        if not hits & tokenize(s.excerpt) or has(POSSIBLE, s.excerpt):
            continue
        if has(r"\b(?:plan|instruction|advice|recommendations?)\b", s.section) or has(
            r"\b(?:should|advised|recommend\w*|consider|plans? to|will|intend|encouraged)\b",
            s.excerpt,
        ):
            continue
        if len(s.excerpt) > 210 or (not s.note and not has(BEHAVIOUR, s.excerpt)):
            continue
        if s.note:
            personal_notes.append(s)
        elif not has("hospital|discharg", s.title):
            clinical.append(s)
    refs = [guide]
    for s in (clinical + personal_notes)[:3]:
        attribution = (
            "In My history you wrote"
            if s.note
            else "Your " + s.title.lower() + " records"
        )
        stamp = " (" + day(s.date) + ")" if s.date else ""
        lead += f" {attribution}{stamp}: “{s.excerpt}”"
        refs.append(s)
    if not clinical:
        lead += " I couldn’t verify from your clinic notes whether you followed that advice."
    elif len(refs) - 1 < len(clinical + personal_notes):
        lead += " Other entries also mention this. Which date do you mean?"
    else:
        lead += " These entries don’t establish how consistently you followed it."
    return Brief("Guidance and your records", lead, refs, "partial")


def contextual(req, rows):
    if req.decision:
        return None
    return advice(req, rows) or conditional(req, rows) or separate_facts(req, rows)


def separate_facts(req, rows):
    """Only split two complete, independent lookup questions.

    Keep shared subjects, relative dates, recommendations and comparisons
    together for the existing scoped narrative or table resolver.
    """
    if req.compare or req.general or req.decision or req.appointment:
        return None
    parts = re.split(
        r"(?:\s+(?:and|also)\s+|[?;]\s*)(?=(?:which|where|what|how long|how often)\b)",
        req.question,
        flags=re.I,
    )
    if len(parts) != 2 or has(
        r"\b(?:it|they|that|those|then|there|both|either|other|between|first|last|earlier|after|before|during|same|also|since|when|this)\b",
        req.question,
    ):
        return None
    sub = [interpret(t) for t in parts]
    if any(
        v.general
        or v.decision
        or v.compare
        or v.appointment
        or v.months
        or v.years
        or v.ambiguous
        for v in sub
    ):
        return None
    a, b = map(need, sub)
    if (
        a.own != b.own
        or a.focus & b.focus
        or not (a.focus - GENERIC and b.focus - GENERIC)
        or not (a.facets or b.facets)
    ):
        return None
    facts = [focused(v, rows, None) for v in sub]
    if any(f and f.outcome not in ("supported", "unknown", "history") for f in facts):
        return None
    kept = [f for f in facts if f and f.rows and not f.details]
    if not kept or any(f and f.details for f in facts):
        return None
    if len(kept) == 1:
        gap = next(v for v, f in zip((a, b), facts) if not f or not f.rows)
        if not gap.facets:
            return None
        return Brief(
            "What I could verify",
            kept[0].lead,
            kept[0].rows,
            "partial",
            "I couldn’t verify " + gap_description(gap.facets) + " for the other part.",
        )
    return Brief(
        "From your records",
        " ".join(f.lead for f in kept),
        list(dict.fromkeys(s for f in kept for s in f.rows)),
        "history" if all(f.outcome == "history" for f in kept) else "supported",
    )
