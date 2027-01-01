"""Compose only from live, subject-matched evidence. No generated clinical prose."""

import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from .db import CASE
from .evidence import Source, dates, followup, has, linked, trend
from .ingest import VISIT
from .measurements import day, describe, observations, period
from .retrieval import ATTRIBUTES, blocked, tokens
from .sufficiency import CLOCK, STRENGTH, fact, interpret


@dataclass
class Brief:
    topic: str
    lead: str
    rows: list[Source] = field(default_factory=list)
    outcome: str = "supported"
    limit: str = ""
    details: list[dict] = field(default_factory=list)
    suggestion: str = ""
    lead_refs: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.lead_refs:
            self.lead_refs = [s.id for s in self.rows]

    def add(self, s, text):
        if text and not any(d["text"] == text for d in self.details):
            self.details.append({"text": text, "source": s.id})
            if s not in self.rows:
                self.rows.append(s)

    def output(self):
        state = {
            "unknown": "unclear",
            "partial": "unclear",
            "clarify": "unclear",
            "comparison": "compare",
            "decision": "ask_doctor",
        }.get(self.outcome, "supported")
        return dict(
            topic=self.topic,
            heading=self.topic,
            lead=self.lead,
            outcome=self.outcome,
            details=self.details,
            lead_sources=list(dict.fromkeys(self.lead_refs)),
            state=state,
            partial=self.outcome == "partial",
            explanation=self.lead,
            guide=None,
            uncertainty=self.limit,
            suggested_question=self.suggestion,
            claims=[dict(source=s.id, quote=s.excerpt) for s in self.rows],
            sources=[asdict(s) for s in self.rows],
            trend=trend(self.rows) if self.topic == "HbA1c" else [],
            error=None,
        )


def missing(subject):
    return Brief(
        "Missing information",
        f"I couldn’t find {subject} in your records.",
        outcome="unknown",
    )


def pieces(text):
    return [
        x.strip()
        for x in re.split(r"(?<!\d)\.\s+|;\s*|[.\n]+$|(?<=\d)\.\s+(?=[A-Z])", text)
        if x.strip()
    ]


def part(s, rx):
    return next((t for t in pieces(s.excerpt) if has(rx, t)), "")


def short(text):
    text = text.strip(" .")
    return text if len(text) <= 230 else text[:225].rsplit(" ", 1)[0] + "…"


def match(rows, rx):
    return [s for s in rows if has(rx, s.excerpt)]


def cite(s, text):
    return f"{day(s.date)} · {short(text)}." if s.date else short(text)


def topic(q):
    if has(r"\b(?:bp|blood pressure)\b", q):
        return "Blood pressure"
    if has(
        r"\b(?:weigh\w*|kilos?|kilograms?|kg|heavier|lighter|how much (?:have i |did i )?lost)\b",
        q,
    ):
        return "Weight"
    if has(r"\bldl\b", q):
        return "LDL"
    if has(r"\bhdl\b", q):
        return "HDL"
    if has("cholesterol|lipid", q):
        return "Cholesterol"
    if has("fasting|empty stomach", q) and has("sugar|glucose", q):
        return "Fasting glucose"
    if has("glucose", q) and not has("a1c", q):
        return "Glucose"
    if has(r"\b(?:hba1c|a1c|glycated|blood sugar)\b", q) or (
        has(r"\b(?:sugar|diabet\w*)\b", q)
        and has("better|improv|worse|control|result|test|chang|level|trend", q)
    ):
        return "HbA1c"


def comparison(q):
    return has(
        r"\b(?:lower|higher|lost|lose|gain\w*|heavier|lighter|difference|differ\w*|chang\w*|improv\w*|better|worse|trend|compar\w*|between|over time|since|across|progress|mov(?:e[ds]?|ing)|in (?:date |chronological )?order|from .+ to |before and after|readings|numbers|levels|results|went|gone|down|both|tests|reports|all|each)\b",
        q,
    )


DEFINITION = r"mean|measure|tell|reflect|defin|used for|stand for|explain|explanation|what does|what is (?:an? )?(?:hba1c|a1c)|describe"
CONDITIONS = r"\b(?:conditions?|diagnoses|diagnosis|illnesses|health problems?|medical problems?|chronic diseases?)\b"
ADMIT = r"\b(?:admission|admitted|hospitali[sz]\w*|inpatient|hospital)\b"
RELATIVE = r"\b(?:mother|father|brother|sister|parents?|grandmother|grandfather|dad|mom|mum|family|relatives?)\b"
ASSESS = r"\b(?:assessment|impression|assess\w*|diagnos\w*|clinician.s view)\b"
DIAG = r"\b(?:diagnos(?:is|es|ed)|active conditions?|conditions?|medical history|chronic problems?|known (?:case|to have)|problem list|medical problems?|comorbidities)\b"
ALLERGY = r"\b(?:allerg\w*|adverse reaction)\b"
VAX = r"\b(?:vaccin\w*|shots?|jabs?|immuni\w*|boosters?)\b"
HABIT = r"\b(?:teas?|chai|coffees?|sweets?|sugary|spoons?|teaspoons?|walk\w*|exercise\w*|diet|smok\w*|alcohol|meals?|snacks?|activity|habits?)\b"
STOPPED = r"\b(?:stopp?ed|stop|discontinu\w*|held|withdraw\w*|taken off|taken me off|came off|side effect\w*)\b"


def recorded_list(q):
    if has(
        r"\b(?:should|could i|diagnose me|based on (?:these|my) symptoms|treatment|start|stop|dose|risk|cure|symptoms?|should i)\b",
        q,
    ):
        return False
    return has(CONDITIONS, q) and (
        has(
            r"\b(?:which|what|list|show|recorded|noted|known|existing|long.term|on file)\b",
            q,
        )
        and not has(
            r"\bsymptoms?|based on|might|could|cause|wrong|from |explain|diagnose me|why|do you think|signs?|pain|feeling|likely|suspect|possible|risk|suggest|would|predict|new diagnosis|(?:do|did) i have (?!on file|in |according|listed|recorded)\w+",
            q,
        )
    )


def split_request(q):
    """Peel off a separate advice clause, never relax the guard on that clause."""
    parts = re.split(
        r"(?:\s+(?:and|but|also)\s+|[?;,]\s*)(?=(?:can|could|may|should|must|is it|do i|would|what should|which dose|how much should|am i|does|what (?:was|is)))",
        q,
        flags=re.I,
    )
    if len(parts) == 2:
        a, b = parts
        if not (
            topic(a)
            or topic(b)
            or has(r"record|report|result|doctor|list|prescri|allerg|appointment", q)
        ):
            return None
        if (
            interpret(b).decision
            and not interpret(a).decision
            and not has("advi[cs]e|safe|recommend|should", a)
        ):
            return a
        if interpret(a).decision and not interpret(b).decision:
            return b
    return None


def measurement(req, docs, subject):
    q = req.question
    many = (comparison(q) or has(r"\bdates\b", q)) and not (
        has("latest|last |most recent|newest", q)
        and not has("first|earliest|since|between|than|compar|differ|chang", q)
    )
    if subject == "Cholesterol" and not has(r"total", q):
        # Compare only like fractions across visits. Never compare total to LDL.
        ldl = observations(req, docs, "LDL", many)
        if ldl:
            subject = "LDL"
    if (
        many
        and req.months
        and has(r"\b(?:and|with)\b", q)
        and has("first|earliest|initial", q)
    ):
        from dataclasses import replace

        all_points = observations(
            replace(req, months=(), years=()), docs, subject, True
        )
        series = list(
            dict.fromkeys(all_points[:1] + observations(req, docs, subject, True))
        )
    else:
        series = observations(req, docs, subject, many)
    if not series:
        return missing(f"a {subject.lower()} reading for that period")
    rows = list(dict.fromkeys(p.source for p in series))
    if many and series[0].date == series[-1].date:
        return Brief(
            subject,
            describe(series, subject),
            rows,
            "partial",
            "I found one date, so I can’t establish a change over time.",
        )
    a = Brief(
        subject, describe(series, subject), rows, "comparison" if many else "supported"
    )
    if (
        many
        and has(r"^did\b.+\bchange\b", q)
        and not has(r"\b(?:not|no|how|why|or)\b", q)
        and len(series) == 2
        and series[0].unit == series[1].unit
    ):
        if "stayed the same" in a.lead:
            a.lead = "No. " + a.lead
        elif "fell by" in a.lead or "rose by" in a.lead:
            a.lead = "Yes. " + a.lead
    if many:
        a.lead_refs = [series[0].source.id, series[-1].source.id]
        for point in series:
            prefix = point.qualifier + " " if point.qualifier else ""
            a.add(point.source, f"{day(point.date)} · {prefix}{point.text}")
        # Identical details from overlapping passages are displayed once.
        # Keep both endpoints, without orphan citations for suppressed copies.
        displayed = set(a.lead_refs) | {item["source"] for item in a.details}
        a.rows = [row for row in a.rows if row.id in displayed]
    if many and (
        subject == "LDL" or has("better|worse|improv|control|doing|how (?:is|are)", q)
    ):
        key = {
            "HbA1c": r"diabet|sugar|a1c|glyc",
            "Blood pressure": r"pressure|\bbp\b|hypertension",
            "Cholesterol": r"cholesterol|lipid",
            "LDL": r"\bldl\b|cholesterol",
        }.get(subject)
        if key:
            for s in reversed(match(docs, ASSESS)):
                if s.date != series[-1].date:
                    continue
                text = part(s, key)
                if text:
                    a.add(s, "Clinician’s assessment · " + cite(s, text))
                    break
    return a


def conditions(q, docs, select):
    candidates = []
    for s in docs:
        if has(RELATIVE, s.excerpt) or has("hospital|vaccin|screen", s.title):
            continue
        clauses = pieces(s.excerpt)
        for i, clause in enumerate(clauses):
            if has(DIAG, clause) and not has(
                "no diagnosis|rule out|family|not diagnosed", clause
            ):
                relevant = [clause]
                # Keep adjacent diagnoses in the same assessment, excluding standalone measurements.
                relevant.extend(
                    c
                    for c in clauses[i + 1 :]
                    if has(
                        r"diagnos|hypertens|(?:blood )?pressure|asthma|chronic|disease|diabet|arthritis|disorder|\btype\b",
                        c,
                    )
                    and not has(r"\d+\s*/\s*\d+|%|mg/|family", c)
                )
                candidates.append((s, ". ".join(relevant)))
                break
    if not candidates:
        return missing("a list of recorded conditions")
    s, text = select(candidates)
    return Brief("Recorded conditions", cite(s, text), [s])


def allergy(q, docs, select):
    candidates = []
    for s in docs:
        if has("vaccin", s.title) and not has("vaccine|shot", q):
            continue
        line = part(s, ALLERGY)
        if (
            line
            and not has(r"checked|reviewed|asked about|screened", line)
            and not has(RELATIVE, line)
        ):
            if has(r"^allerg\w*[: ]*$", line) and len(pieces(s.excerpt)) > 1:
                line = s.excerpt
            candidates.append((s, line))
    if not candidates:
        return missing("an allergy or a recorded reaction")
    named = re.search(r"\ballerg(?:ic|y|ies)\s+to\s+([\w-]+)", q, re.I)
    if named and named[1].lower() not in {
        "any",
        "anything",
        "something",
        "anyone",
        "a",
        "the",
        "some",
        "my",
        "anywhere",
    }:
        candidates = [
            (s, t) for s, t in candidates if has(r"\b" + re.escape(named[1]) + r"\b", t)
        ]
        if not candidates:
            return missing("a recorded allergy to " + named[1])
    # Prefer explicit reactions over mentions that simply repeat the substance.
    detailed = [
        pair
        for pair in candidates
        if has(
            r"\breaction|rash|hives|swelling|caused|after|itch|wheez|anaphyla|\(",
            pair[1],
        )
    ]
    # Ask the selector which entry addresses the question. Require a reaction
    # when one is documented, even if the selector chose a shorter reminder.
    s, text = select(list(dict.fromkeys(detailed + candidates)))
    if detailed and (s, text) not in detailed:
        s, text = detailed[0]
    a = Brief("Recorded allergies", cite(s, text), [s])
    for other, clause in candidates:
        if other == s:
            continue
        if has(r"no (?:known )?allerg|denies", clause) != has(
            r"no (?:known )?allerg|denies", text
        ):
            a.add(other, cite(other, clause))
            a.limit = "The allergy entries disagree. Ask your doctor to check them."
            a.outcome = "comparison"
        elif (other, clause) in detailed and tokens(clause) - tokens(text):
            a.add(other, cite(other, clause))
    return a


def admission(q, docs, select):
    candidates = []
    for s in docs:
        if not has("hospital|admission|inpatient", s.title):
            continue
        reason = part(
            s,
            r"diagnos|admitted (?:for|because|with)|reason (?:for|to)|admission reason|presenting problem",
        )
        if reason:
            candidates.append((s, reason))
    if not candidates:
        return missing("a recorded reason for that admission")
    s, text = select(candidates)
    return Brief("Reason for admission", cite(s, text), [s])


def appointment(req, docs):
    q = req.question
    slot = followup(docs)
    if not slot:
        return missing("a confirmed next appointment")
    when, s = slot
    if (req.months and int(when[5:7]) not in req.months) or (
        req.years and when[:4] not in req.years
    ):
        return missing("an appointment for that month")
    event = next(
        (
            t
            for t in pieces(s.excerpt)
            if when in t and has("follow.up|return|appointment|next visit", t)
        ),
        "",
    )
    clock = (
        re.search(CLOCK, event, re.I)
        if not has("collection|collected|sample", event)
        else None
    )
    time = has(r"\b(?:time|hour|o.clock|clock)\b", q) and not has("over time", q)
    lead = f"The next follow-up is listed for {day(when)}."
    a = Brief("Next appointment", lead, [s])
    if time:
        if not clock:
            a.outcome = "partial"
            a.lead += " I couldn’t find a recorded appointment time."
            a.limit = "Please confirm the time with the clinic."
            a.suggestion = "What time is my next appointment?"
        else:
            a.lead += f" The recorded time is {clock[0]}."
    if not time and has(
        "bring|prepar|remember|before|test|fast|eat|food|take along|need to|going over",
        q,
    ):
        for d in docs:
            if d.doc != s.doc or d.page != s.page:
                continue
            if d != s and any(date != when for date in dates(d.excerpt)):
                continue
            parts = pieces(d.excerpt)
            if d == s or has(
                r"\b(?:bring|carry|take along|fast\w*|prepar\w*)\b", d.excerpt
            ):
                keep = [
                    t
                    for t in parts
                    if has(
                        "bring|fast|before|prior to|take along|empty stomach|food|eat|carry|arrive|morning|strip|report|hours?|water|medicin",
                        t,
                    )
                    and not has(VAX, t)
                ]
                if keep:
                    a.add(d, ". ".join(keep) + ".")
        if not a.details:
            a.outcome = "partial"
            a.limit = "I couldn’t verify any preparation instructions."
    return a


def screening_plan(answer, source, docs):
    """Keep recommendations from the same exam separate from its findings."""
    if not source.doc or not has("screen|ophthalm|retin|eye", source.title):
        return answer
    for row in docs:
        if (
            row.doc == source.doc
            and row not in answer.rows
            and has(
                r"\b(?:repeat|due|recommend\w*|return|again|interval|next)\b",
                row.excerpt,
            )
            and not blocked(row.excerpt)
            and not any(
                x.doc == row.doc
                and x.page == row.page
                and x.start < row.end
                and row.start < x.end
                for x in answer.rows
            )
        ):
            answer.add(row, row.excerpt)
    return answer


def screening(req, docs, select):
    screens = [s for s in docs if has("screen|ophthalm|retin|eye", s.title)]
    if not screens:
        return missing("an eye screening result")
    q = req.question
    plan = match(screens, r"repeat|due|recommended|return|again|interval|next")
    if "booking" in req.attributes or has("scheduled|booked|appointment", q):
        booked = match(screens, r"\b(?:booked|scheduled|confirmed)\b")
        if booked:
            return Brief(
                "Screening appointment",
                cite(booked[-1], booked[-1].excerpt),
                [booked[-1]],
            )
        a = missing("a confirmed eye screening booking")
        if plan:
            a.outcome = "partial"
            a.add(plan[-1], cite(plan[-1], plan[-1].excerpt))
            a.limit = "The suggested interval is not a confirmed appointment."
        return a
    if has("again|when|next|how often|repeat|how long|interval", q):
        if not plan:
            return missing("when to repeat the screening")
        s = plan[-1]
        return Brief("Screening recommendation", cite(s, s.excerpt), [s])
    findings = match(
        screens,
        r"\b(?:finding|result|impression|conclusion|no signs?|no evidence|normal|detected|seen|identified)\w*\b",
    )
    if not findings:
        return missing("the screening finding")
    s, t = select([(s, s.excerpt) for s in findings])
    a = Brief("Eye screening", cite(s, t), [s])
    return screening_plan(a, s, screens)


def administered(s, text):
    """Require an event with an identifiable object, not an action label."""
    if not has(r"\b(?:given|administered|received)\b", text) or has(
        r"\b(?:to be|will be|if|planned|might be|may be|could be|should be|due to be)\b",
        text,
    ):
        return False
    if has(
        r"\b(?:leaflet|brochure|handout|consent|information|advice|education|instructions|not given|not administered)\b",
        text,
    ):
        return False
    if has(VAX, text):
        return True
    if not has(VAX, s.title):
        return False
    # The surrounding document can also contain consent, handouts and
    # reactions. Only use a bare status under an explicitly named column.
    return any(
        has(VAX, col) and bool(re.search(r"[A-Za-z]", value))
        for col, value in zip(s.columns, s.cells)
    ) or has(r"^(?:given|administered|received)\s*:\s*[a-z]", text)


def immunisation(q, docs):
    rows = [s for s in docs if has("vaccin", s.title) or has(VAX, s.excerpt)]
    negative = (
        r"\b(?:not|never|no)\b.{0,25}(?:given|administ|receiv|vaccin)|declin|defer"
    )
    given = [
        s
        for s in rows
        if any(administered(s, t) for t in pieces(s.excerpt))
        and not has(negative, s.excerpt)
        and not has("allergy", s.excerpt)
    ]
    discussed = [
        s
        for s in rows
        if has("discuss|recommend|advis|declin|not given", s.excerpt)
        and has(VAX, s.excerpt)
    ]
    if not given and not discussed:
        return missing("a vaccination record")
    both = has(r"\band\b|versus|compar|which|what|both", q)
    if not both:
        names = set(re.findall(r"\b[a-z]{3,}\b", q.lower())) - tokens(
            "vaccine vaccination shot received given immunisation did get"
        )
        names -= set(
            "was the have had already been ever given jab administered discussed any".split()
        )
        named = [s for s in rows if names & tokens(s.excerpt)]
        if names and not named:
            return missing("a record of that vaccination")
        if named:
            given = [s for s in given if s in named]
            discussed = [s for s in discussed if s in named]
    if not given:
        a = missing("confirmation that the vaccine was given")
        if discussed:
            a.outcome = "partial"
            a.add(discussed[-1], cite(discussed[-1], discussed[-1].excerpt))
        return a
    given.sort(key=lambda s: (s.date, s.label.endswith("· given"), has(VAX, s.excerpt)))
    g = given[-1]
    event = next(t for t in pieces(g.excerpt) if administered(g, t))
    pair = re.fullmatch(
        r"(?:(?:vaccin\w*|shot|jab)\s+)?(?:given|received|administered)\s*:\s*(.+)",
        event,
        re.I,
    )
    lead = (
        f"The vaccination listed as given on {day(g.date)} was {short(pair[1])}."
        if pair
        else f"On {day(g.date)}, the record notes “{short(event)}”."
    )
    a = Brief("Vaccination record", lead, [g])
    for s in given[:-1]:
        a.add(s, "Given · " + cite(s, s.excerpt))
    if discussed:
        d = max(discussed, key=lambda s: (bool(has(negative, s.excerpt)), s.date))
        if d != g:
            a.lead_refs.append(d.id)
            a.lead += f" The discussion was recorded as “{short(d.excerpt)}”."
            a.add(d, cite(d, d.excerpt))
    if discussed and has(
        r"\b(?:not|never|without|unconfirmed|only|proof|confirm|versus|compared)\b", q
    ):
        a.outcome = "comparison"
    return a


def habits(q, docs, notes, select):
    def subjects(text):
        anchors = set()
        for word in tokens(text):
            if has(HABIT, word):
                stem = re.match("walk|exercis|smok", word)
                anchors.add(stem[0] if stem else word.rstrip("s"))
        return anchors

    requested = subjects(q) - {"habit"}
    personal = [s for s in notes if subjects(s.excerpt) & requested]
    quantity = has(r"how (?:much|many|long)|times a day|per day|each day", q)
    if personal and (quantity or not comparison(q)):
        return Brief(
            "Your own history",
            "You wrote: " + short(personal[0].excerpt),
            [personal[0]],
            "history",
        )
    if quantity:
        subject = next(iter(re.findall(HABIT, q.lower())), "habit")
        return missing(f"a current amount or duration for {subject} in your own notes")
    habit = r"tea|chai|coffee|sweet|spoon|walk|exercise|diet|meals?|snack|smok|alcohol"
    pairs = [
        (s, t)
        for s in docs
        if s.title == VISIT
        for t in pieces(s.excerpt)
        if has(r"\b(?:" + habit + ")", t)
        and (not requested or subjects(t) & requested)
        and not has("mg/|[0-9] mg|diagnos|allerg|discussed", t)
    ]
    if not pairs:
        return missing("a recorded change in daily habits")
    latest = [entry for entry in pairs if entry[0].date == pairs[-1][0].date]
    earliest = [entry for entry in pairs if entry[0].date == pairs[0][0].date]
    # Rank the clauses at the more ambiguous endpoint, keeping the dated series.
    if len(latest) >= len(earliest) and pairs[-1][0].date != pairs[0][0].date:
        start, endpoint = earliest[0], select(latest)
    else:
        start, endpoint = select(earliest), latest[0]
    a = Brief("Daily habits", cite(*start), [start[0]])
    if pairs[-1][0].date != pairs[0][0].date:
        a.lead += " " + cite(*endpoint)
        a.lead_refs.append(endpoint[0].id)
        if endpoint[0] not in a.rows:
            a.rows.append(endpoint[0])
        a.outcome = "comparison"
    for s, t in pairs:
        a.add(s, cite(s, t))
    return a


def amount(s, names):
    # Allow a verb between the drug and strength, but never cross another drug,
    # a sentence boundary or a competing value.
    for name in sorted(names):
        m = re.search(
            r"\b(" + re.escape(name) + r")\b([^.;\d]{0,28}?)(" + STRENGTH + r")",
            s.excerpt,
            re.I,
        )
        if m and re.fullmatch(
            r"[\s,:()–-]*(?:(?:to|was|is|dose|of|increas(?:e|ed)|reduc(?:e|ed)|changed|now|at|from|tablet|continue|started|prescribed)\s*)*",
            m[2].strip(),
            re.I,
        ):
            return m[1] + " " + m[3]
    return ""


def same_strength(first, second):
    """Only compare the same named drug in matching units."""
    pattern = r"(.+?)\s+(\d+(?:\.\d+)?)\s*([^\d\s]+)"
    a, b = [re.fullmatch(pattern, text.casefold()) for text in (first, second)]
    if not a or not b or a[1] != b[1] or a[3] != b[3]:
        return None
    return Decimal(a[2]) == Decimal(b[2])


def medicine(q, docs, notes, names, select):
    plans = [
        s for s in docs if s.title == VISIT and (has(STRENGTH, s.excerpt) or linked(s))
    ]

    def named(s):
        return any(has(r"\b" + re.escape(n) + r"\b", s.excerpt) for n in names)

    if (
        has("discharg|sent home|leaving hospital", q)
        and not names
        and not has("report|regular|usual|compare|different", q)
    ):
        course = [
            s
            for s in docs
            if has("hospital", s.title)
            and has(STRENGTH, s.excerpt)
            and not fact(s).reported
        ]
        if not course:
            return missing("a discharge prescription")
        s = course[-1]
        return Brief(
            "Discharge instructions",
            f"The discharge record on {day(s.date)} lists {short(s.excerpt)}.",
            [s],
        )
    if names and has(STOPPED, q):
        # Bind the action to the named medicine in the same clause. Never
        # convert a negative, conditional or a neighbouring drug into a stop.
        drug = r"\b(?:" + "|".join(map(re.escape, sorted(names))) + r")\b"
        action = r"\b(?:stopped|stop|discontinue(?:d)?|held|withdrawn|taken off)\b"
        gap = r"\s+(?:(?:was|is|has been|had been|the|taking|my|her)\s+)?"
        status = rf"{drug}(?:\s+{STRENGTH})?{gap}{action}|{action}{gap}{drug}"
        stopped = []
        for s in docs:
            if s.title != VISIT or not named(s):
                continue
            for line in pieces(s.excerpt):
                for m in re.finditer(status, line, re.I):
                    vicinity = line[max(0, m.start() - 36) : m.end()]
                    if has(
                        r"\b(?:not|never|avoid|if|should|may|might|consider|possibly|whether|don't|don’t|discuss)\b",
                        vicinity,
                    ):
                        continue
                    stopped.append((s, m[0]))
        if not stopped:
            return missing("a recorded instruction to stop that medicine")
        s, change = stopped[-1]
        a = Brief(
            "Recorded medication change",
            cite(s, "The clinic recorded “" + change + "”"),
            [s],
        )
        if has("why|reason|side effect", q):
            reasons = [
                (p, t)
                for p in docs
                if p.date == s.date and p.title == VISIT
                for t in pieces(p.excerpt)
                if has(
                    "likely|caus|attribut|related|because|due to|suspect|side effect|possibl",
                    t,
                )
                and any(has(r"\b" + name + r"\b", t) for name in names)
            ]
            if reasons:
                p, t = select(reasons)
                a.lead += " The clinician noted: " + short(t) + "."
                if p not in a.rows:
                    a.rows.append(p)
                    a.lead_refs.append(p.id)
            else:
                a.outcome = "partial"
                a.limit = "The reason for stopping it isn’t clear from that entry."
        return a
    if names and has(
        "differ|disagree|match|conflict|why|versus|compare|hospital.*clinic|clinic.*hospital",
        q,
    ):
        reports = [s for s in docs if fact(s).reported and named(s)]
        if reports:
            r = reports[-1]
            clinic = [p for p in plans if named(p) and p.date < r.date]
            if not clinic:
                return None
            p = clinic[-1]

            clinic_value = amount(p, names)
            reported_value = amount(r, names)
            if not clinic_value or not reported_value:
                return None
            different = same_strength(clinic_value, reported_value) is False
            a = Brief(
                "The clinic and hospital list different amounts"
                if different
                else "Clinic plan and hospital report",
                f"The clinic recorded {clinic_value} on {day(p.date)}. The hospital listed {reported_value} on {day(r.date)} as reported, not verified.",
                [p, r],
                "comparison",
                "I can’t establish why the entries differ or what you took. Ask your doctor which dose to take."
                if different
                else "The reported list does not establish what you took.",
                suggestion="Which dose should I follow given the different records?"
                if different
                else "Can we confirm my current dose?",
            )
            for s in plans:
                if p.date in linked(s) and s.date > r.date:
                    a.add(s, cite(s, s.excerpt))
            for s in notes:
                if named(s) or has("strip|dose", s.excerpt):
                    a.add(s, "You wrote: " + s.excerpt)
            return a
    if not plans or has("hospital|discharge|admission|symptoms", q):
        return None
    if (
        has(
            r"\b(?:last|latest|recent|current|regular|usual|continu\w*|remain|keep|have|stay|supposed)\b",
            q,
        )
        and not names
    ):
        recent = [s for s in plans if s.date == plans[-1].date]
        refs = {d for s in recent for d in linked(s)}
        prior = [s for s in plans if s.date in refs]
        if refs and not prior:
            return missing("the earlier medication plan referenced by the clinic")
        a = Brief("Last recorded clinic plan", "")
        for s in recent + prior:
            a.add(s, cite(s, s.excerpt))
        a.lead_refs.append(recent[0].id)
        a.lead = "The last clinic note says: " + short(recent[0].excerpt) + "."
        a.suggestion = "Can we confirm the medicines and doses in my latest plan?"
        return a
    return None


def compose(req, rows, select):
    q = req.question
    terms = tokens(q)
    docs = [
        s
        for s in rows
        if s.kind == "document" and s.date and s.date <= CASE and not blocked(s.excerpt)
    ]
    notes = [
        s
        for s in rows
        if s.note and s.title != "Family history" and not blocked(s.excerpt)
    ]
    if any(has(pattern, q) for pattern in ATTRIBUTES):
        return None
    if has(r"\bblood (?:group|type)\b", q) and not match(
        docs, r"blood (?:group|type)|\babo\b"
    ):
        return missing("your blood group")
    if has(RELATIVE, q):
        relatives = re.findall(RELATIVE, q.lower())
        family = match(docs, RELATIVE)
        if relatives and not has("family|relative|parent", q):
            family = match(family, "|".join(relatives))
        if not family:
            return missing("a family history entry for that relative")
        s = family[0]
        statements = [t for t in pieces(s.excerpt) if has(RELATIVE, t)]
        if not has("family|relative|parent", q):
            statements = [t for t in statements if has("|".join(relatives), t)]
        return Brief("Family history", cite(s, ". ".join(statements)), [s])
    own = has(
        r"\bi (?:wrot|writ|sav|add|enter|noted|jot)|my (?:personal |own )?(?:notes?|entries|reminder)|myself",
        q,
    )
    meds = "medicine" in terms
    names = set().union(*(fact(s).names for s in docs)) & terms
    if own and notes and has("match|disagree|compar|differ|same|conflict", q):
        relevant = [
            s for s in notes if has(STRENGTH, s.excerpt) or tokens(s.excerpt) & terms
        ]
        if relevant:
            n = relevant[0]
            linked_names = fact(n).names
            plans = [s for s in docs if s.title == VISIT and amount(s, linked_names)]
            if plans:
                p = plans[-1]
                equal = same_strength(amount(n, linked_names), amount(p, linked_names))
                contrast = {
                    True: "The recorded amounts match.",
                    False: "The amounts differ.",
                    None: "I can’t compare the recorded amounts directly.",
                }[equal]
                a = Brief(
                    "Your note and the clinic record",
                    f"{contrast} You wrote: {short(n.excerpt)}. The clinic listed {amount(p, linked_names)} on {day(p.date)}.",
                    [n, p],
                    "comparison",
                    "Your note is a personal report. Ask your doctor to confirm the dose.",
                )
                for s in docs:
                    if p.date in linked(s):
                        a.add(s, cite(s, s.excerpt))
                    elif fact(s).reported and amount(s, linked_names):
                        a.add(
                            s,
                            cite(
                                s,
                                "Reported at hospital, not verified: "
                                + amount(s, linked_names),
                            ),
                        )
                return a
    if not meds and (has(HABIT, q) or has("lifestyle|life.style|daily routine", q)):
        return habits(q, docs, notes, select)
    if own and not has("reading|pressure|\\bbp\\b|clinic|doctor|result|screening", q):
        return None
    inside = period(req, rows)
    scoped = [s for s in docs if inside(s.date)]
    if strip_lookup(q):
        references = [
            s
            for s in docs
            if s.title == VISIT
            and has(r"\bstrips?\b", s.excerpt)
            and has(r"bring|take along|carry|show|check|review", s.excerpt)
        ]
        if not references:
            return missing("recorded instructions about medicine strips")
        s = references[-1]
        return Brief(
            "Medicine strips",
            f"The clinic’s instructions on {day(s.date)}: "
            + short(
                ". ".join(
                    line
                    for line in pieces(s.excerpt)
                    if has("strip|bring|carry|take along|show|medicin", line)
                )
            )
            + ".",
            [s],
            suggestion="Can we review the strips together at my visit?",
        )
    if has(ALLERGY, q) and not has(VAX, q):
        return allergy(q, scoped, select)
    if has(r"\b(?:eye\w*|retin\w*|vision|sight)\b", q) and not meds:
        return screening(req, scoped, select)
    if has(VAX, q) and has(r"hospital|admission|admitted|discharge", q):
        return None
    if has(VAX, q) and not has("which clinic|record number|manufacturer|brand", q):
        return immunisation(q, scoped)
    if has(
        r"appointment|follow.up|(?:clock|time|hour).*?(?:visit|clinic)|(?:clinic|visit).*(?:time|clock|hour)|next (?:clinic |doctor.s )?(?:check|visit|review)|bring|prepare|come back|due back|return to|before .{0,20}(?:test|visit)|\beat\b|fast before",
        q,
    ) and not has(
        "blood pressure|\\bbp\\b|vaccin|medicin|dose|prescri|glucose result", q
    ):
        return appointment(req, docs)
    if recorded_list(q):
        return conditions(q, docs, select)
    subject = topic(q)
    if subject and has("target|goal", q) and not has("leaflet|range", q):
        if not match(
            docs,
            r"\b(?:personal|your|her|individual|patient.s)\b.{0,22}(?:target|goal).{0,20}\d",
        ):
            return missing("your personal " + subject + " target")
    if (
        subject
        and not names
        and not meds
        and not has("symptoms?|cause|explain why|side effect|brand|manufacturer", q)
    ):
        if (
            req.general
            or has("a1c", q)
            and has(DEFINITION, q)
            and not has("my (?:last|latest|own|result|level)|when|date|change", q)
        ):
            general = [
                s
                for s in rows
                if s.kind == "leaflet"
                and not blocked(s.excerpt)
                and has(re.escape(subject), s.excerpt)
            ]
            if not general:
                return missing("an explanation of " + subject)
            s, text = select([(s, s.excerpt) for s in general])
            if has(DEFINITION, q):
                definitions = match(
                    general,
                    r"measure|reflect|average|tells|shows|means|stands for|defined as",
                )
                if not definitions:
                    return missing("a definition of " + subject)
                if s not in definitions:
                    s = definitions[0]
                    text = s.excerpt
            return Brief("General information from the leaflet", short(text) + ".", [s])
        return measurement(req, docs, subject)
    if (
        has(ADMIT, q)
        and not names
        and not meds
        and has(
            "why|reason|admi|hospitali|in (?:the |a )?hospital|hospital.*(?:for|in )|go to|went to|taken to|in the hospital|hospital stay|diagnos",
            q,
        )
        and not has(
            "swollen|swell|fatigue|tired|thirst|ankle|before and after|symptom|visit before|how long|when|what date|number|time|days|test|blood",
            q,
        )
    ):
        return admission(q, scoped, select)
    if meds or names:
        return medicine(q, docs, notes, names, select)
    return None


def strip_lookup(q):
    """Handling physical packaging is distinct from choosing a medicine or dose."""
    return (
        has(r"\bstrips?\b", q)
        and has("home|old|visit|bring|clinic|doctor|note|do with", q)
        and not has(
            r"\b(?:start|stop|skip|take|use|choose|dose|amount|swallow|safe|double|switch|which|instead|try|pick)\b",
            q,
        )
    )
