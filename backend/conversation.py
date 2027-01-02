"""Compose related observations without treating a user's previous words as facts."""

import calendar
import re
from dataclasses import dataclass
from datetime import date

from .events import Event
from .reader import has, keys, month, months, named_topic
from .retrieval import blocked

# Restrict calculations to non-clinical observations with a unit and cadence.
# Do not join drug doses, desired targets, generic instructions or family data.
WORDS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
]
NUM = r"(?:\d{1,4}|" + "|".join(WORDS) + ")"
AMOUNT = (
    rf"(?P<low>{NUM})(?:\s*(?:to|[-–])\s*(?P<high>{NUM}))? "
    r"(?P<unit>cups?|glasses|glass|mugs?|bottles?|servings?|portions?|cans?|minutes?|hours?)"
)
PERIOD = r"(?P<period>daily|weekly|(?:a|per|each|every) (?:day|week)|most (?:days|mornings|evenings))"
ITEM = r"(?P<item>[a-z]+(?: [a-z]+){0,5}?)"
PATTERNS = (
    rf"(?P<action>drinks|eats|has) {AMOUNT} of {ITEM} {PERIOD}",
    rf"(?:has )?(?:cut|reduced|increased) {ITEM} (?:down )?to {AMOUNT} {PERIOD}",
    rf"(?P<action>walks|cycles|swims|runs|exercises) (?:for )?(?P<approx>about |around )?{AMOUNT} {PERIOD}",
)
ACTIVITY = {
    "walks": "walking",
    "cycles": "cycling",
    "swims": "swimming",
    "runs": "running",
    "exercises": "exercising",
}
UNITS = {
    u.rstrip("s")
    for u in [
        "cups",
        "mugs",
        "bottles",
        "servings",
        "portions",
        "cans",
        "minutes",
        "hours",
    ]
} | {"glass"}
RELATIVE = r"mother|father|sister|brother|grandmother|grandfather|daughter|son|aunt|uncle|cousin|sibling|niece|nephew|wife|husband|partner"
RESTRICTION = r"\b(if|should|could|may|might|until|after|before|unless|instead|advised|planned|recommended|goal|denies|except|only|sometimes)\b"


def observed(g):
    s = g.first
    return (
        s.kind == "document"
        and s.date
        and not s.columns
        and not has(
            r"\b(?:family|instructions?|plan|advice|recommendations?|target|prescription)\b",
            s.section,
        )
        and not has(RESTRICTION, g.text)
    )


def label(g):
    day = date.fromisoformat(g.first.date)
    return f"{day.day} {day:%B %Y}"


def unit(word):
    return "glass" if word in ("glass", "glasses") else word.removesuffix("s")


def requested_units(question):
    """Keep count nouns, excluding modal auxiliaries before a subject."""
    text = re.sub(
        r"\bcan(?=\s+(?:i|you|we|they|he|she|it|this|that|these|those)\b)",
        "",
        question.lower(),
    )
    return {unit(w) for w in re.findall("[a-z]+", text)} & UNITS


def count(token):
    return int(token) if token.isdigit() else WORDS.index(token)


def amount(lo, hi, noun):
    n = str(lo) if lo == hi else f"{lo} to {hi}"
    return n + " " + noun + ("" if lo == hi == 1 else "es" if noun == "glass" else "s")


@dataclass(frozen=True)
class Observation:
    source: Event
    item: str
    action: str
    low: int
    high: int
    unit: str
    period: str
    approx: bool

    @property
    def value(self):
        return ("about " if self.approx else "") + amount(
            self.low, self.high, self.unit
        )

    @property
    def statement(self):
        if self.action in ACTIVITY.values():
            return f"you were {self.action} for {self.value} {self.period}"
        return f"you were {self.action} {self.value} of {self.item} {self.period}"


def clauses(pool):
    """Split only independent activities sharing the same implicit actor.

    Each clause carries the original highlight(s) covering that predicate.
    A continued line about a second activity cannot support the first.
    """
    actions = (
        r"walks|swims|cycles|runs|exercises|drinks|eats|has|takes|cut|reduced|increased"
    )
    boundary = re.compile(rf" and (?:now )?(?=(?:{actions}) )")
    for g in pool:
        if not observed(g):
            continue
        text = g.text.lower().rstrip(".")
        if not re.match(rf"(?:now )?(?:{actions}) ", text) or has(
            r"\b(?:not|never|avoid|no|sometimes|but|or)\b", text
        ):
            continue
        offset = 0
        for clause in boundary.split(text):
            start = text.index(clause, offset)
            offset = start + len(clause)
            start += g.first.start
            rows = tuple(
                r for r in g.rows if r.start < start + len(clause) and r.end > start
            )
            if rows and clause in " ".join(r.excerpt for r in rows).lower():
                yield Event(rows), clause.removeprefix("now ")


def observations(pool):
    for g, clause in clauses(pool):
        for pattern in PATTERNS:
            m = re.fullmatch(pattern, clause)
            if not m:
                continue
            d = m.groupdict()
            low, high = count(m["low"]), count(m["high"] or m["low"])
            u = unit(m["unit"])
            verb = d.get("action")
            if high < low or (verb in ACTIVITY) != (u in ("minute", "hour")):
                continue
            item = d.get("item") or ACTIVITY[verb]
            if has(r"\b(no|not|medication|medicine|pills?|tablets?|or|and)\b", item):
                continue
            action = ACTIVITY.get(
                verb, {"drinks": "drinking", "eats": "eating"}.get(verb, "having")
            )
            period = m["period"]
            if not period.startswith("most"):
                period = "a week" if "week" in period else "a day"
            yield Observation(
                g, item, action, low, high, u, period, bool(d.get("approx"))
            )
            break


def compare(first, last, reply, question):
    refs = first.source.rows + last.source.rows
    start, end = label(first.source), label(last.source)
    if not (
        set(first.item.split()) <= set(last.item.split())
        or set(last.item.split()) <= set(first.item.split())
    ):
        return reply(
            [("Those entries describe different items. Which one should I check?", [])],
            condition="clarify",
        )
    activity = first.action == last.action and first.action in ACTIVITY.values()
    # Time spent on an active day can be compared without knowing how
    # many days were active. Never extrapolate a weekly or monthly total.
    daily_duration = activity and "a week" not in (first.period, last.period)
    totals = has(
        r"\b(total\w*|overall|combined|weekly|monthly|per week|per month|how often|more often)\b",
        question,
    )
    if daily_duration and totals:
        return reply(
            [
                (f"On {start}, {first.statement}.", first.source.rows),
                (f"On {end}, {last.statement}.", last.source.rows),
            ],
            "Those durations alone don’t establish the total time over each period.",
        )
    if (
        first.unit != last.unit
        or (first.period != last.period and not daily_duration)
        or first.action in ("eating", "drinking")
        and last.action in ("eating", "drinking")
        and first.action != last.action
    ):
        return reply(
            [
                (f"On {start}, {first.statement}.", first.source.rows),
                (f"On {end}, {last.statement}.", last.source.rows),
            ],
            "The units or schedules differ, so I can’t give a direct difference.",
        )
    lo, hi = first.low - last.high, first.high - last.low
    if lo == hi == 0:
        change = "The amount stayed the same."
    elif lo <= 0 <= hi:
        change = "The ranges overlap, so there isn’t a single direction of change."
    else:
        direction = "fewer" if lo > 0 else "more"
        low, high = sorted((abs(lo), abs(hi)))
        number, noun = amount(low, high, first.unit).rsplit(" ", 1)
        prefix = "about " if first.approx or last.approx or low != high else ""
        change = f"That works out to {prefix}{number} {direction} {noun} {last.period}."
        if daily_duration:
            length = "shorter" if lo > 0 else "longer"
            ordered = months(question)
            if (
                len(ordered) == 2
                and has(r"^(did|was|were|is|are)\b", question)
                and has(r"\bthan\b", question)
                and not has(r"\b(not|never|or)\b", question)
            ):
                longer = has(r"\b(more|longer)\b", question)
                shorter = has(r"\b(less|shorter)\b", question)
                if bool(longer) != bool(shorter):
                    increased = (lo < 0) == (ordered[0] == month(last.source.first))
                    prefix_answer = "Yes. " if increased == bool(longer) else "No. "
                else:
                    prefix_answer = ""
            else:
                prefix_answer = ""
            change = (
                prefix_answer
                + f"Your typical {last.action} time was {prefix}{number} {noun} {length} in {end.split(' ', 1)[1]} than in {start.split(' ', 1)[1]}."
            )
        if first.action in ("eating", "drinking", "having"):
            change = f"You were {first.action} {prefix}{number} {direction} {noun} {last.period}."
    if first.action in ("eating", "drinking", "having"):
        summary = f"You went from {first.value} of {first.item} on {start} to {last.value} of {last.item} on {end}."
        return reply([(change, refs), (summary, refs)], condition="comparison")
    return reply(
        [
            (change, refs),
            (f"On {start}, {first.statement}.", first.source.rows),
            (f"By {end}, {last.statement}.", last.source.rows),
        ],
        condition="comparison",
    )


def linked_difference(q, turns, reply, selector=None):
    """Bind an elliptical difference to a unique pair of live quantities."""
    if (
        not turns
        or not turns[-1]
        or len(months(q)) > 1
        or not has(
            r"\b(?:apart|difference|longer|shorter|more|less|fewer|by how much)\b", q
        )
    ):
        return
    if has(
        r"\d|\b(?:not|never|total|average|percent\w*|before|after|since|should|could|if|would)\b",
        q,
    ):
        return
    units = requested_units(q)
    if not units and has(r"\b(?:durations?|longer|shorter)\b", q):
        units = {"minute", "hour"}
    values = [v for v in observations(turns[-1]) if not units or v.unit in units]
    if (
        len(values) == 1
        and units
        and len(turns) >= 2
        and has(r"\b(?:between|apart|two|both|these|those|them)\b", q)
    ):
        # The two endpoints may have been discussed in successive turns.
        # Never search past a gap or choose between competing quantities.
        values.extend(v for v in observations(turns[-2]) if v.unit in units)
    if len(values) != 2:
        return
    a, b = sorted(values, key=lambda v: v.source.first.date)
    if (a.item, a.action, a.unit) != (
        b.item,
        b.action,
        b.unit,
    ) or a.source.first.date == b.source.first.date:
        return
    if periods := months(q):
        # A single named endpoint can narrow a pair from the last reply.
        # It must be the later endpoint, never a new period or two entries
        # from different years sharing a month. Require a named subject.
        if (
            not units
            or month(b.source.first) != periods[0]
            or month(a.source.first) == periods[0]
            or not named_topic(q) & keys(a.item + " " + a.action)
        ):
            return
    # A magnitude modifier of the difference is not a new activity.
    # Keep any subject that follows it for the independent identity check.
    request = re.sub(
        r"\bhow (?:big|large|small|great) (?:is|was) (?=(?:that|this|the) difference\b)",
        "",
        q,
        flags=re.I,
    )
    subject = named_topic(
        re.sub(r"\b(?:work out|calculate|compute|determine)\b", "", request, flags=re.I)
    ) - keys(
        "apart duration durations those these times between them figures amounts that"
    )
    if subject - keys(a.item + " " + a.action):
        # Only resolve an indirect name for an already bound quantity.
        # The model cannot supply operands, select a different unit or
        # override a missing source. A new named subject remains a new query.
        if not (
            hasattr(selector, "completion")
            and len(units) == 1
            and has(r"\b(?:these|those|them|their|this|that|it)\b", q)
        ):
            return
        from .reading import ask

        decision = ask(
            selector,
            "Does the question refer to the same specific activity or item in both records? "
            "Choose different for a new activity, a different subject or any uncertainty. "
            "A shared measurement unit alone is not enough.",
            dict(question=q, recorded=[v.statement for v in (a, b)]),
            ["different", "same"],
        )
        if decision != "same":
            return
    return compare(a, b, reply, q)


def quantities(q, resolved, pool, reply, turns):
    difference = has(
        r"\b(fewer|less|more|longer|shorter|difference|compare|change[ds]?|reduction|drop|increase[ds]?)\b",
        q,
    )
    if not (
        difference or has(r"\b(how much|how many|how long|amount|quantity)\b", resolved)
    ):
        return
    if has(
        r"\b(why|advice|recommended|supposed|should|prescribed|goal|target|plan|asked|doctor said|what if)\b",
        resolved,
    ):
        return
    years = set(re.findall(r"\b(?:19|20)\d\d\b", q))
    candidates = [
        a for a in observations(pool) if keys(a.item.split()[-1]) & keys(resolved)
    ]
    if candidates and years:
        candidates = [a for a in candidates if a.source.first.date[:4] in years]
        if not candidates:
            return reply(
                [
                    (
                        "I couldn’t find a matching amount for that year. Which other visit should I check?",
                        [],
                    )
                ],
                condition="unknown",
            )
    # For an elliptical comparison, bind to the observations that were
    # actually shown. A stale ID cannot contribute an operand or a quote.
    if turns and difference and resolved != q and not months(q):
        active = {s.id for turn in turns[-2:] for event in turn for s in event.rows}
        anchored = [a for a in candidates if any(s.id in active for s in a.source.rows)]
        if len(anchored) == 2:
            candidates = anchored
        elif not candidates and not (
            keys(q)
            - keys(
                "how much what was that difference more less fewer longer shorter so approximately daily a day"
            )
        ):
            linked = [
                a
                for a in observations(pool)
                if any(s.id in active for s in a.source.rows)
            ]
            if len(linked) == 2 and linked[0].item == linked[1].item:
                candidates = linked
    if not candidates:
        return
    # Do not borrow an old drink, activity or quantity after a topic switch.
    explicitly_named = named_topic(q)
    if explicitly_named and not any(
        keys(a.item) & explicitly_named for a in candidates
    ):
        return
    units = requested_units(q)
    if units:
        candidates = [a for a in candidates if a.unit in units]
    if not candidates:
        return reply(
            [
                (
                    "I couldn’t find a measurement in that unit. Would you like to see the wording of the entry?",
                    [],
                )
            ],
            condition="unknown",
        )
    requested = months(q) or months(resolved)
    if difference:
        requested = months(resolved)
    seq = sorted(candidates, key=lambda a: a.source.first.date)
    if len({v.item.split()[-1] for v in seq}) != 1:
        return reply(
            [("Which activity or item would you like me to compare?", [])],
            condition="clarify",
        )
    # Only carry the earlier observation forward when the user actually
    # asked for it. Never assume the current value persisted to another visit.
    first = has(r"\b(first|initial|earliest|originally)\b", resolved)
    scoped = [a for a in seq if not requested or month(a.source.first) in requested]
    if difference and first and len(requested) == 1 and scoped and seq[0] not in scoped:
        scoped.insert(0, seq[0])
    if not scoped:
        # A qualitative observation can answer part of a quantity question.
        item = seq[0].item.split()[-1]
        matches = []
        for g, clause in clauses(pool):
            if month(g.first) in requested and re.fullmatch(
                r"(?:drinks|takes|eats) " + re.escape(item) + r" with(?:out)? [a-z ]+",
                clause,
            ):
                matches.append((g, clause))
        if len(matches) == 1:
            g, clause = matches[0]
            detail = clause.split(" ", 1)[1]
            verb = {"drinks": "drinking", "eats": "eating", "takes": "having"}[
                clause.split()[0]
            ]
            return reply(
                [(f"On {label(g)}, you were {verb} {detail}.", g.rows)],
                "I couldn’t find an amount for that visit.",
            )
        return reply(
            [
                (
                    "I couldn’t find an amount for that visit. Would you like to check a different month?",
                    [],
                )
            ],
            condition="unknown",
        )
    if len(requested) > 2:
        return reply(
            [("Which two visits would you like to compare?", [])], condition="clarify"
        )
    if len({a.source.first.date for a in scoped}) != len(scoped):
        return reply(
            [
                (
                    "There are several entries for the same date. Which one did you mean?",
                    [],
                )
            ],
            condition="clarify",
        )
    if (
        difference
        and len(scoped) == 2
        and set(requested) <= {month(a.source.first) for a in scoped}
    ):
        return compare(*scoped, reply, q)
    if (
        difference
        and len(scoped) > 2
        or not difference
        and len(scoped) > 1
        and not (first or has(r"\b(latest|last|recent)\b", resolved))
    ):
        return reply(
            [("Which visit would you like to use?", [])],
            condition="clarify",
            choices=list(
                dict.fromkeys(
                    calendar.month_name[month(a.source.first)] for a in scoped
                )
            )[:4],
        )
    v = scoped[0] if first else scoped[-1]
    gap = (
        "I only found one matching amount, so I can’t calculate the change."
        if difference
        else ""
    )
    statement = f"On {label(v.source)}, {v.statement}."
    if has(r"\b(?:cut|reduced)\b", v.source.text) and v.action == "having":
        statement = f"By {label(v.source)}, you had cut back to {v.value} of {v.item} {v.period}."
    return reply([(statement, v.source.rows)], gap)


def relatives(q, pool, reply):
    names = set(re.findall(rf"\b({RELATIVE})\b", q.lower()))
    if has(r"\bparents?\b", q):
        names.update(("mother", "father"))
    if not names and not has(r"\bfamily history\b", q):
        return
    facts = []
    for g in pool:
        if (
            g.first.kind != "document"
            or g.first.columns
            or (months(q) and month(g.first) not in months(q))
        ):
            continue
        m = re.fullmatch(
            rf"(?:her |his |the patient.s )?({RELATIVE}) (had|has|was diagnosed with|did not have|may have|has no) ([^.?!]+)\.?",
            g.text,
            re.IGNORECASE,
        )
        if m and (not names or m[1].lower() in names):
            facts.append((m[1].lower(), m[2].lower() + " " + m[3], g))
    if not facts:
        return reply(
            [
                (
                    "I couldn’t find a family history entry that answers that. Do you remember which visit you discussed it at?",
                    [],
                )
            ],
            condition="unknown",
        )
    if has(r"\b(which|what) (?:of my )?parent\b", q):
        topic = keys(q) - keys("parents parent health condition problem")
        matches = [f for f in facts if topic and topic <= keys(f[1])]
        if matches:
            facts = matches
            names.clear()
        elif topic:
            return reply(
                [
                    (
                        "I couldn’t match that specific detail to either parent. Would you like me to summarise the family history?",
                        [],
                    )
                ],
                condition="unknown",
            )
    # Compare documented labels, without inferring absence or equivalence
    # from different wording, negated findings or uncertain diagnoses.
    similarity = has(r"\b(same|share[d]?|common|alike|different|identical)\b", q)
    topic = keys(q) - keys(
        RELATIVE.replace("|", " ") + " parents family history medical health issue "
        "condition problem illness diagnosis disorder disease same share shared common "
        "different identical alike have diagnosed suffer from recorded listed"
    )
    if similarity and len(names) == 2 and not topic and len(facts) <= 6:
        rows = tuple(r for _, _, g in facts for r in g.rows)
        details = [(f"Your {n} {v}.", g.rows) for n, v, g in facts]
        if len(facts) != 2 or {n for n, _, _ in facts} != names:
            return reply(
                details, "I need a clear entry for each person to compare them."
            )
        labels = [
            re.fullmatch(r"(?:had|has|was diagnosed with) (.+)", v.lower())
            for _, v, _ in facts
        ]
        if not all(labels) or any(
            has(
                r"\b(no|not|never|possible|suspected|probable|likely|and|or|without|unknown)\b|[,;/?]",
                m[1],
            )
            for m in labels
        ):
            return reply(
                details, "I can't confirm a shared diagnosis from those entries."
            )
        same = labels[0][1] == labels[1][1]
        different = bool(has(r"\bdifferent\b", q))
        direct = has(r"^(did|do|does|has|have|was|were|is|are)\b", q) and not has(
            r"\b(not|never)\b", q
        )
        prefix = ("Yes. " if same != different else "No. ") if direct else ""
        summary = (
            "Both entries list the same condition."
            if same
            else "The family history lists different conditions for them."
        )
        return reply([(prefix + summary, rows), *details], condition="comparison")
    # Do not treat an unrelated recorded condition as confirmation.
    if has(r"^(did|does|has|was|is)\b", q):
        detail = keys(q) - keys(
            "my parents family history have ever any related condition health issue disorder diagnosis diagnosed mother father grandmother grandfather sister brother son daughter"
        )
        if detail and not any(detail <= keys(f[1]) for f in facts):
            return reply(
                [
                    (
                        "I couldn’t verify that specific detail about your family. Would you like a summary of the family history I found?",
                        [],
                    )
                ],
                condition="unknown",
            )
    if len(facts) > 6:
        return reply(
            [("Which relative would you like to check first?", [])], condition="clarify"
        )
    missing = sorted(names - {name for name, _, _ in facts})
    gap = (
        ("I couldn’t find a matching entry for your " + " or your ".join(missing) + ".")
        if missing
        else ""
    )
    if (
        len(facts) == 2
        and facts[0][0] != facts[1][0]
        and facts[0][2].first.doc == facts[1][2].first.doc
    ):
        (a, x, left), (b, y, right) = facts
        return reply(
            [(f"Your {a} {x}, and your {b} {y}.", left.rows + right.rows)], gap
        )
    return reply(
        [(f"Your {name} {predicate}.", g.rows) for name, predicate, g in facts], gap
    )


def rationale(q, ranked, reply):
    # An explicitly labelled purpose is distinct from a claim about what
    # caused a patient's symptoms. Keep both statements in the same document.
    if (
        not has(r"\b(why|purpose|reason)\b", q)
        or not has(
            r"\b(check\w*|screen\w*|tests?|exam\w*|important|needed|necessary)\b", q
        )
        or has(r"\b(cause\w*|because|due to|blame)\b", q)
    ):
        return
    possible = [
        h.event
        for h in ranked
        if h.matches
        and h.event.first.kind == "document"
        and (not months(q) or month(h.event.first) in months(q))
        and not h.event.first.columns
    ]
    reasons = [
        g
        for g in possible
        if has(r"\b(why|purpose|reason for|rationale)\b", g.first.section)
        and has(r"\b(can|could|may|because|in order to)\b", g.text)
    ]
    if len(reasons) != 1:
        return
    reason = reasons[0]
    related = next(
        (
            g
            for g in possible
            if g.first.doc == reason.first.doc
            and g != reason
            and has(
                r"\b(?:screening|testing|check\w*|exam\w*) is (?:still )?(?:needed|important|necessary|recommended) (?:when|even|if)\b",
                g.text,
            )
        ),
        None,
    )
    parts = [(reason.text, reason.rows)]
    if related:
        verb = re.fullmatch(r"([A-Z][a-z]+) is still needed when (.+)\.", related.text)
        if verb:
            parts.append(
                (
                    f"That’s why {verb[1].lower()} is still important even when {verb[2]}.",
                    related.rows + reason.rows,
                )
            )
        else:
            parts.append((related.text, related.rows))
    return reply(parts)


def compose(q, resolved, pool, ranked, reply, turns):
    if (
        blocked(resolved)
        or q.count("?") > 1
        or has(r"\b(?:my notes?|my history|i wrote|i added|leaflet)\b", q)
    ):
        return
    if has(rf"\b(?:{RELATIVE}|parents?|family history)\b", q):
        return relatives(q, pool, reply)
    if (
        turns
        and has(r"\b(they|both|them|their)\b", q)
        and has(r"\b(same|share[d]?|common|different|identical)\b", q)
    ):
        prior = turns[-1]
        people = {
            m[1].lower()
            for g in prior
            if (m := re.match(rf"({RELATIVE})\b", g.text, re.I))
        }
        if len(people) == 2:
            return relatives(q + " " + " ".join(sorted(people)), prior, reply)
    # Resolve the object of an intake question before broad topic lookups.
    # A matching action or unit alone cannot identify the thing consumed.
    item = re.search(
        r"\b(?:how much|how many)\s+([\w -]+?)\s+(?:did|do|was|am|have) i (?:eat|drink|ate|drank|eating|drinking|having)\b",
        q,
        re.IGNORECASE,
    )
    if not item:
        item = re.search(
            r"\b(?:did i|do i) (?:drink|eat) ([\w -]+?)(?=\s+(?:in|by|at|on|during|when|before|after)\b|[?.]|$)",
            q,
            re.IGNORECASE,
        )
    if item:
        obj = named_topic(item[1]) - keys("extra additional")
        if obj and not any(
            obj <= keys(g.text)
            for g in pool
            if g.first.kind == "document" and not g.first.columns
        ):
            return reply(
                [
                    (
                        "I couldn’t verify that specific item. Do you remember how it was described at the visit?",
                        [],
                    )
                ],
                condition="unknown",
            )
    if explanation := rationale(q, ranked, reply):
        return explanation
    if (
        has(r"\b(?:stop(?:ped)?|quit|give[n]? up|gave up|still|continue[d]?)\b", q)
        and has(r"\b(?:drink\w*|eat\w*)\b", q)
        and len(months(q)) == 1
    ):
        # "No sugar" applies to the item, not to the activity.
        hits = []
        for g, clause in clauses(pool):
            if month(g.first) not in months(q):
                continue
            match = re.fullmatch(
                r"(takes|drinks|eats) ([a-z]+(?: [a-z]+){0,3}) (with(?:out)? [a-z ]+)\.?",
                clause,
                re.IGNORECASE,
            )
            if (
                match
                and keys(match[2].split()[-1]) & keys(q)
                and not (keys(match[3]) & keys(q))
                and not has(r"\b(?:never|not|no|without|with|if|sugar.free)\b", q)
                and not (
                    keys(q)
                    - keys(
                        "quit completely stopped stop given give gave up drinking eating still continued altogether entirely already any longer anymore"
                    )
                    - keys(match[2])
                )
            ):
                hits.append((g, match))
        if len(hits) == 1:
            g, m = hits[0]
            verb = "eating" if m[1].lower() == "eats" else "drinking"
            if (
                verb == "drinking"
                and not has("drink", q)
                or verb == "eating"
                and not has("eat", q)
            ):
                return
            prefix = (
                "No" if has(r"\b(stop\w*|quit|give[n]? up|gave up)\b", q) else "Yes"
            )
            return reply(
                [
                    (
                        f"{prefix}. On {label(g)}, you were still {verb} {m[2]} {m[3]}.",
                        g.rows,
                    )
                ]
            )
    return quantities(q, resolved, pool, reply, turns)


def findings(q, pool, reply):
    """Summarise an unambiguous document's explicit narrative result."""
    topic = keys(q) - keys("show findings outcome test check result reveal find")
    if not topic:
        return
    docs = {
        g.first.doc
        for g in pool
        if g.first.kind == "document"
        and topic <= keys(g.first.title)
        and (not months(q) or month(g.first) in months(q))
    }
    if len(docs) != 1:
        return
    facts = [
        g
        for g in pool
        if g.first.doc in docs
        and not g.first.columns
        and has(r"^(?:result[s]?|conclusion|impression)$", g.first.section)
    ]
    if not 1 <= len(facts) <= 3:
        return
    parts = []
    for g in facts:
        text = g.text
        if has(r"^no ", text):
            text = f"Your {g.first.title.lower()} showed no " + text[3:]
        parts.append((text, g.rows))
    return reply(parts)
