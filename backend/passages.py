"""Subject and attribute retrieval over page rows, free text and live notes."""

import re
from calendar import month_abbr, month_name
from dataclasses import dataclass
from functools import lru_cache

from .db import CASE
from .evidence import Source, has
from .measurements import hospital_boundary, period
from .retrieval import STOP, blocked, tokens
from .sufficiency import RULES, STRENGTH

# Synonyms describe vocabulary, not document slots, expected values or answers.
LEXICON = {
    "walk": r"walk(?:ing|s|ed)?",
    "sleep": r"sleep\w*|insomnia|waking|woke",
    "paper": r"paper|sheets?|stationery|stock",
    "vaccine": r"vaccin\w*|inoculat\w*|immuni[sz]\w*|jabs?|shots?|injections?",
    "swelling": r"puffy|swollen|swell\w*|oedema|edema",
    "dizziness": r"dizz\w*|light[ -]?headed\w*|vertigo",
    "fatigue": r"tired\w*|exhaust\w*|fatigue\w*|weary",
    "thirst": r"parched|thirst\w*",
    "pulse": r"heart rate|pulse(?: rate)?|hr",
    "breathing": r"breathless\w*|shortness of breath|dyspn[o]?ea|breathing",
    "pain": r"pain\w*|ach(?:e|ing|es)|hurt\w*|sore",
    "physiotherapy": r"physio(?:therapy)?|physical therapy",
    "kidney": r"renal|kidneys?",
    "medicine": r"medication\w*|meds?|tablets?|pills?|drugs?|medicines?|prescri\w*",
    "site": r"where|site|location|part of (?:my|the) body",
    "reaction": r"reaction\w*|react(?:ed)?",
    "frequency": r"how often|how frequently|frequency|how many times",
    "bring": r"bring|carry|take along",
    "size": r"size|how (?:large|big|wide|long|tall)|diameter",
    "colour": r"colou?r|shade|hue|tint",
    "pressure": r"bp|blood pressure",
    "vision": r"eye(?:s|sight)?|vision|sight",
    "weight": r"weight|weigh(?:ed|s)?",
    "rash": r"rash(?:es)?|hives",
    "dose": r"dosage|dose|strength|milligrams?",
    "volume": r"volume|millilit(?:er|re)s?",
    "symptom": r"symptoms?|complaints?|signs?|problems?",
    "test": r"tests?|investigations?",
    "admission": r"on admission|when admitted|at admission",
    "discharge": r"(?:at |on )?discharge",
    "report": r"report\w*|told|tell|said|mention\w*",
    "effect": r"(?:possible )?(?:adverse|side)[ -]effects?",
    "laterality": r"which side|which (?:arm|leg)|left or right|right or left",
    "temperature": r"temp(?:erature)?",
    "hospital": r"hospital\w*|inpatient|admi(?:t\w*|ssion)",
}
ALIASES = [(re.compile(r"\b(?:" + v + r")\b", re.I), k) for k, v in LEXICON.items()]
# Discourse, speaker and time cues are checked separately from the entity.
FILLER = STOP | set(
    """
    recorded written previous current newest earliest reading readings value values measured
    patient into actually report nurse doctor clinician mentioned own myself noted having
    experience experienced experiencing develop developed suffer suffering gave given receive
    received used use side around shows found see who another recommendation recommended
    recommend cause causing possible chart checks mean checking tested test tests treatment
    take prescribed instructions scheduled advice advised wanted asked past personal times
    long need routine day seeing diagnosis reason following document according expect symptoms
    follow up come place entry know concerned specifically planned plan initial today years
    ago visit clinic everything include including done whether taking needed repeat due number
    positive negative left right discuss discussed being ask suggested recently taken receiving
    exactly diagnosed might feels related prescribe performed instructed without details
    occurred going time work under write wrote saved added entered trend comparison symptom
    """.split()
)
FACETS = {
    "site": (
        r"\b(?:site|route|location|deltoid|thigh|arm|buttock|shoulder)\b"
        r"|\b(?:on|in|over|under|near|at) (?:the |your |my )?(?:left|right|both|lower|upper) [a-z]+\b"
    ),
    "laterality": r"\b(?:left|right|both|bilateral)\b",
    "quantity": r"\b(?:(?<![\d/-])(?!\d{4}\b)\d+(?:\.\d+)?(?![/-]\d)|zero|one|two|three|four|five|six|seven|eight|nine|ten|half|once|twice)\b",
    "dose": STRENGTH,
    "volume": r"\b\d+(?:\.\d+)?\s*(?:ml|millilit(?:er|re)s?|lit(?:er|re)s?|L)\b(?!\s*/)",
    "admission": r"\badmission\b",
    "discharge": r"\bdischarge\b",
    "frequency": RULES["frequency"][1]
    + r"|\b(?:per day|each day|each night|every \d+ hours?|bd|od|tid|qds)\b",
    "reaction": r"\b(?:reaction|reacted|tolerated|adverse event|immediate effects?)\b",
    "effect": r"side effects?|adverse effects?|may cause|can cause|possible reactions?",
    "colour": r"\b(?:colou?r|shade|hue|tint)\b",
    "size": r"\b\d+(?:\.\d+)?\s*(?:mm|cm|m|inch(?:es)?|ft|kg|lb)\b",
    "bring": r"\b(?:bring|carry|take along|pack)\b",
    "interval": r"\b(?:due|repeat|next|return|interval|recommen\w*|follow.up)\b",
    "duration": RULES["duration"][1],
    "time": RULES["time"][1],
    "brand": RULES["brand"][1],
    "cause": RULES["cause"][1],
    "date": r"\b(?:administered|received|given|started|stopped|performed|on|date)\b|\d{4}-\d\d-\d\d",
}
POSSIBLE = r"possible (?:side )?effects?|may cause|could cause|can cause|side effects?|watch for|risk of|adverse effects?"
PLANNED = r"\b(?:future|planned|next|due|scheduled|recommend\w*|will|should|advised|to be given|consider|return in|plan to|repeat in)\b"
FAMILY = r"\b(?:family|mother|father|parent|sister|brother|aunt|uncle|grandmother|grandfather|daughter|son|mum|mom|dad)\b"
NEGATIVE = r"\b(?:no|not|denie[sd]|never|without|absent|negative|none)\b"
REPORTED = r"\b(?:reported|reports|patient states|patient says|unverified|not verified|not checked)\b"
GENERIC = {"medicine", "vaccine", "hospital", "vision"}


def tokenize(text):
    for rx, term in ALIASES:
        text = rx.sub(term, text)
    return {
        w.removesuffix("s") if len(w) > 4 and not w.endswith(("ss", "us", "is")) else w
        for w in re.findall(r"[a-z][a-z0-9]+", text.lower())
        if w not in FILLER or w in GENERIC
    }


@lru_cache(maxsize=2048)
def features(text):
    return frozenset(tokenize(text))


@dataclass(frozen=True)
class Need:
    focus: frozenset[str]
    facets: tuple[str, ...]
    future: bool
    previous: bool
    own: bool

    def needs_current_quantity(self, question):
        return "quantity" in self.facets and has(
            r"\b(?:do i|am i|now|today|these days|currently|at present)\b", question
        )


def need(req):
    q = req.question
    fields = [k for rx, k in ALIASES if k in FACETS and rx.search(q)]
    # Attribute labels do not count as the named entity. Keep an explicit
    # requested column separate from the scope of the document.
    fields.extend(
        k for k in req.attributes if k in FACETS and k not in ("cause", "date")
    )
    if (
        "frequency" in fields
        and "medicine" not in tokenize(q)
        and has(r"screen|repeat|return|follow.up|interval|recom|check", q)
    ):
        fields = ["interval" if k == "frequency" else k for k in fields]
    if has(r"\bhow (?:long|many days)\b", q):
        fields = [k for k in fields if k != "size"]
        fields.append("duration")
    if has(r"\b(?:volume|millilit(?:er|re)s?)\b", q):
        fields = [f for f in fields if f != "dose"]
        fields.append("volume")
    elif "dose" not in fields and "vaccine" in tokenize(q) and has("how much", q):
        fields.append("dose")
    if not fields and has(r"\bhow (?:many|much)\b", q):
        fields.append("quantity")
    if has("which (?:arm|leg)", q) and "vaccine" in tokenize(q):
        fields = ["site" if k == "laterality" else k for k in fields]
    if (
        has(r"\b(?:why|cause of|reason for|make me|caused? my)\b", q)
        and "effect" not in fields
    ):
        fields.append("cause")
    future = "interval" in fields or has(
        PLANNED + r"|\b(?:again|another|recommended)\b", q
    )
    if future and has(r"\b(?:when|again|recommend\w*|due|interval)\b", q):
        fields.append("interval")
    elif has(r"\b(?:when|what date|which day)\b", q):
        fields.append("date")
    own = has(
        r"\bi (?:write|wrote|saved|added|entered)|my (?:own |personal )?(?:notes?|history|entry)\b",
        q,
    )

    # A reporting frame introduces the finding to look for. Preserve the
    # document type for requests about the examination itself (e.g. its date).
    subject = re.sub(
        r"\b(?:did (?:my |the )?|does (?:my |the )?)(?:exam(?:ination)?|assessment|report|evaluation) (?:show|find|say|reveal|note|indicate)\b",
        "",
        q,
        flags=re.I,
    )
    if hospital_boundary(q):
        # Scope the date using the stay, without requiring the preceding
        # or subsequent record to name the hospital in its own text.
        subject = re.sub(
            r"\b(?:hospital|admission|admitted|discharged?)\b", "", subject, flags=re.I
        )
    dates = {a.lower() for a in (*month_name, *month_abbr)}
    return Need(
        frozenset(tokenize(subject) - set(FACETS) - dates - {"go", "went", "into"}),
        tuple(dict.fromkeys(fields)),
        future,
        has(r"\b(?:previous|prior|preceding)\b", q),
        own,
    )


@dataclass(frozen=True)
class Candidate:
    source: Source
    score: int

    @property
    def preview(self):
        s = self.source
        return " · ".join(
            filter(None, [s.date, s.title, s.context[:72], s.excerpt[:225]])
        )


def search(req, n, rows, field=None):
    """Conjunctive entity matching. Titles provide context, never a value."""
    q = req.question
    inside = period(req, rows)
    focus = n.focus - GENERIC or n.focus
    # Prefer the requested report itself over a later incidental mention.
    # Only apply this preference within subject- and field-matched evidence.
    document_terms = tokens(q) & {
        "screen",
        "hospital",
        "clinic",
        "prescription",
        "laboratory",
        "leaflet",
    }
    results = []
    by_doc = {}
    for s in rows if field == "effect" else []:
        if s.doc and not blocked(s.excerpt):
            by_doc.setdefault(s.doc, set()).update(features(s.excerpt))
    for s in rows:
        if (
            blocked(s.excerpt + " " + s.context)
            or s.date
            and (s.date > CASE or not inside(s.date))
        ):
            continue
        if (s.kind == "leaflet") != req.general or n.own and not s.note:
            continue
        t = s.excerpt
        local = s.section + " " + t
        if has(FAMILY, local + " " + s.title) and not has(FAMILY, q):
            continue
        if has(POSSIBLE, local) and field != "effect" and not has(POSSIBLE, q):
            continue
        if (
            not n.future
            and has(PLANNED, t)
            and field not in ("bring", "frequency", "duration", "effect")
            and not has(PLANNED, q)
        ):
            continue
        words = set(tokenize(t) if s.note else features(t))
        context = set(
            tokenize(s.title + " " + s.context)
            if s.note
            else features(s.title + " " + s.context)
        )
        if (n.focus & {"vaccine", "hospital"}) - words - context:
            continue
        if field and not has(FACETS[field], t + " " + " ".join(s.columns)):
            continue
        if field == "date" and (
            "vaccine" in n.focus
            and not has(r"\b(?:given|administered|received|vaccinated)\b", t)
        ):
            continue
        if field == "date" and has(NEGATIVE, t):
            continue
        if (
            not n.previous
            and not req.compare
            and not s.columns
            and has(r"\b(?:previous(?:ly)?|prior|earlier|historical)\b", t)
            and has(r"\b(?:current|now|today|latest|recent)\b", q)
        ):
            continue
        if not field and not focus:
            continue
        if (
            not field
            and not words & focus
            and not (s.section and focus and focus <= features(s.section))
        ):
            continue
        # A field in a medication subsection may depend on its preceding line.
        other = focus - words - context
        if other:
            if not (
                field == "effect"
                and other <= by_doc.get(s.doc, set())
                and has("prescription", s.title)
            ):
                continue
        if not focus and not n.own and not field:
            continue
        if not focus and field and not has(FACETS[field], t):
            continue
        score = (
            6 * len(words & focus)
            + 2 * len(context & focus)
            + int(bool(s.cells)) * 2
            + int(bool(s.note))
        )
        if document_terms and not s.note and document_terms & tokens(s.title):
            score += 6
        if has(REPORTED, t) and has("tell|report|mention|told", q):
            score += 3
        if has(PLANNED, t) == n.future:
            score += 2
        if field and has(r"^(?:\w+ )?" + field + r"\b", t):
            score += 3
        results.append(Candidate(s, score))
    results.sort(
        key=lambda v: (v.score, v.source.date or "", -v.source.start), reverse=True
    )
    if has(r"\b(?:first|earliest|initial|oldest|latest|most recent|current)\b", q):
        results.sort(
            key=lambda x: x.source.date or "",
            reverse=not has(r"\b(first|earliest|initial|oldest)\b", q),
        )
    seen = set()
    unique = []
    for c in results:
        key = (c.source.doc, c.source.note, c.source.date, c.source.start, c.source.end)
        if key not in seen:
            unique.append(c)
            seen.add(key)
    return unique
