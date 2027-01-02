"""Safe changes of point of view for dated, single-subject history.

Keep the predicate intact. The model can vary the grammar and placement of a
verified date, but it cannot change the speaker, the amount or the polarity.
"""

import re
from datetime import date

from .reader import has

PAST = {
    "drinks": "drank",
    "walks": "walked",
    "runs": "ran",
    "eats": "ate",
    "works": "worked",
    "uses": "used",
    "wears": "wore",
    "lives": "lived",
    "feels": "felt",
    "reports": "reported",
    "denies": "denied",
    "does not": "did not",
    "has": "had",
    "is": "were",
    "smokes": "smoked",
    "cycles": "cycled",
    "swims": "swam",
    "sleeps": "slept",
    "exercises": "exercised",
}

# Only use these inflections for a recorded personal activity. In particular
# an order or a medication list is not evidence that an action took place.
ACTIVITY_PAST = {**PAST, "takes": "took"}


def history_verbs(g):
    if has(
        r"^(?:history|social history|lifestyle|daily habits|habits|symptoms)$",
        g.first.section,
    ):
        return ACTIVITY_PAST
    return {}


def forms(g):
    s = g.first
    # A single explicit patient subject permits ordinary past-tense
    # predicates outside the small dictionary of elliptical chart verbs.
    text = re.sub(r"^(?:the )?patient +", "", g.text, flags=re.I)
    explicit = text != g.text
    # An activity can qualify an observation. Keep the entire phrase
    # attached and do not reinterpret it as a cause or a calendar date.
    scope = re.sub(
        r"\b(?:after|before)(?= [a-z]+ing(?: [a-z]+){0,3}\.?$)", "", text, flags=re.I
    )
    if (
        getattr(s, "kind", None) != "document"
        or not s.date
        or s.columns
        or not has(
            r"^(?:social history|history|habits|symptoms|lifestyle|reason for visit|daily habits)$",
            s.section,
        )
        or has(
            r"\b(?:if|unless|should|might|must|may|until|would|could|today|tomorrow|yesterday|family|she|he|her|his|they|mother|father|patient|advised|last|since|previous|ago|before|after|earlier|next|later)\b",
            scope,
        )
    ):
        return
    text = text.strip().rstrip(".")
    if has(r"[!?;:]|\.(?!\d)|\b(?:and|but|or) (?:has|is|does|now|\w+s)\b", text):
        return
    match = re.fullmatch(r"(" + "|".join(PAST) + r") (.+)", text, re.IGNORECASE)
    if match:
        verb, rest = match.groups()
        predicate = PAST[verb.lower()] + " " + rest
    elif explicit and re.fullmatch(r"[a-z]+ed .+", text, re.I):
        predicate = text
    elif has(r"^no ", text) and has(
        r"^(?:history|reason for visit|symptoms)$", s.section
    ):
        predicate = "had no " + text[3:]
    elif (
        has(r"^(?:history|symptoms|reason for visit)$", s.section)
        and re.fullmatch(
            r"(?:occasional|intermittent|persistent|mild|frequent|recurrent) [a-z -]+",
            text,
            re.I,
        )
        and not has(
            r"\b(?:risk|history|possible|suspected|denies|reported by|of note|plan|use|screening)\b",
            text,
        )
    ):
        predicate = "had " + text[0].lower() + text[1:]
    else:
        return
    day = date.fromisoformat(s.date)
    stamp = f"{day.day} {day:%B %Y}"
    if has(r"\b(?:visit|clinic)\b", s.title):
        yield f"At your visit on {stamp}, you {predicate}."
    yield f"On {stamp}, you {predicate}."
    yield f"You {predicate}."
    yield f"You {predicate} on {stamp}."


def instruction(g):
    return has(
        r"\b(?:guidance|advice|warnings?|urgently|when to|instructions?|plan|recommendations?|precautions?)\b",
        g.first.section,
    ) or has(
        r"^(?:rest|do not|avoid|keep|take|stop|check|return|repeat|seek|contact|call|reduce|use|continue|start|drink|eat)\b|\b(?:should|must|do not)\b",
        g.text,
    )


def present(g, text):
    """Keep instructions attributed to the document, even on model failure."""
    s = g.first
    if s.kind != "document" or s.columns:
        return text
    if instruction(g):
        # Keep the complete condition and never present a plan as personal
        # medical advice issued by the assistant.
        stamp = (
            f" dated {date.fromisoformat(s.date):%d %B %Y}".replace("dated 0", "dated ")
            if s.date
            else ""
        )
        return f"Your {s.title.lower()}{stamp} gives this guidance. “{g.text}”"
    if text.strip(" .") == g.text.strip(" ."):
        personal = next(forms(g), None)
        if personal:
            return personal
        if s.date and has(
            r"^(?:history|social history|symptoms|daily habits|lifestyle)$", s.section
        ):
            stamp = date.fromisoformat(s.date)
            return f"Your {stamp:%B %Y} note says “{text.strip()}”"
    return text
