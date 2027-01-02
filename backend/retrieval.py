"""Shortlisting and conservative expansion. Topic numbers have no special meaning."""

import re
from collections import Counter
from datetime import date
from functools import lru_cache
from math import log

from .evidence import LAB, VISIT, followup, has, linked

STOP = set(
    """a as so still other one ones those both either thing someone anyone else ve ever really back feeling felt feel beginning pile mention something went recent most told was am does there anything what which when where why how have be about in with for to did are were like on at of the these this that it from my is has do me and any them had i you can please say says show check different difference changed changes change got get between listed tell list tell much many amount amounts same after before each over been than now should all records record papers medical notes note documents document down last latest first next earlier later new old again more then they during compared compare result results information time will would could had happen happened happening during conditions health put listed each look""".split()
)
# Normalize broad concepts, leaving names, negations and numbers in the original.
TERMS = [
    (
        "medicine",
        r"medicines?|medications?|meds?|tablets?|pills?|strips?|drugs?|prescri\w*|dos(?:e|es|age)|mg\b(?!/)",
    ),
    ("fatigue", r"tired\w*|fatigue\w*|exhausted|weary|worn out"),
    (
        "thirst",
        r"thirst\w*|parched|dry mouth|(?:can|could)(?:not|n['’]t) get enough to drink",
    ),
    ("sugar", r"sugars?|glucose|hba1c|a1c|glycated"),
    ("allergy", r"allerg\w*|reaction\w*"),
    ("family", r"family|father|mother|sister|brother|parent\w*|relative\w*"),
    ("vaccine", r"vaccin\w*|immuni\w*|jabs?|shots?|boosters?|injection\w*"),
    ("eye", r"eyes?|vision|retin\w*|sight"),
    ("hospital", r"admi\w*|discharg\w*|hospital\w*|inpatient"),
    (
        "follow",
        r"follow[- ]?up|appointment\w*|(?:next|upcoming|coming|future|before (?:my|the)) (?:\w+ ){0,2}(?:visit|check.?up|review)|return|prepare|preparation|bring|(?:want|asked|told) (?:me|us) (?:to (?:come )?)?back|come back",
    ),
    ("pressure", r"pressure|bp|hypertension"),
    ("swelling", r"swell\w*|swollen|puffy|puffiness|ankles?|oedema|edema"),
    ("tea", r"tea|chai"),
    ("cholesterol", r"choleste?rol|lipid\w*|ldl|hdl"),
    ("kidney", r"kidneys?|renal|creatinine|egfr"),
    ("screen", r"screen\w*|eye[- ]?check"),
    ("colour", r"colou?r\w*|hue|shade"),
]


def tokens(s):
    t = s.lower()
    words = set(re.findall(r"[a-z][a-z0-9]+", t)) - STOP
    words.update(re.findall(r"\b\d+(?:[.-]\d+)*\b", t))
    return words | {name for name, rx in TERMS if has(r"\b(?:" + rx + r")\b", t)}


@lru_cache(maxsize=512)
def document_terms(text):
    return frozenset(tokens(text))


def decision_text(q):
    # A reporting verb can be mistaken for a medical action, especially
    # when another sentence contains a modal. Only normalize verbs with
    # an explicit discourse object. Keep all remaining safety cues intact.
    q = re.sub(
        r"\b(?:(?:take|walk|talk|guide|lead) (?:me|us) through|"
        r"give (?:me|us)(?= (?:(?:an?|the|short|brief|full|detailed|clear|simple|plain) ){0,3}"
        r"(?:overview|description|account|explanation|summary|recap|outline|breakdown)\b))",
        "explain",
        q,
        flags=re.I,
    )
    # A polite reporting request can govern a past-tense clause. Remove
    # only its framing modal. Independent decisions still need screening.
    if not has(
        r"\b(?:should|must|might|need|safe|advise|recommend\w*|suggest\w*|choose|decide|best|now|today|tomorrow|next|to (?:take|start|stop|change|increase|reduce)|can i|could i|may i|would i)\b",
        q,
    ):
        # Plural changes in a request about the past are a noun. Keep
        # imperatives, permission, and any treatment context intact.
        if has(r"\b(?:from|during|at|since|between)\b", q) and not has(
            r"\b(?:dos\w*|medic\w*|drug\w*|tablet\w*|treat\w*|prescri\w*|therapy|mg)\b",
            q,
        ):
            q = re.sub(r"\bchanges\b", "differences", q, flags=re.I)
        q = re.sub(
            r"^(?:please )?(?:can|could|would) you (?:please )?(?:describe|explain|summari[sz]e|review|recap|outline|walk me through) (?=(?:what|how|when|which|where|whether)\b.{0,42}\b(?:did|was|were|had|\w+ed)\b)",
            "",
            q,
            flags=re.I,
        )
    # A discourse verb can be the object of a topic switch. Keep the
    # rest of the request intact for medication and action screening.
    q = re.sub(
        r"\bswitch(?:ing)? (?:back )?to (?=compar(?:e|ing)\b|discuss(?:ing)?\b|review(?:ing)?\b|reading\b|talking about\b)",
        "",
        q,
        flags=re.I,
    )
    # A demonstrative or article governing a measurement noun is not an
    # instruction to perform that action. Preserve all other action words.
    if (
        has(r"\b(?:percent(?:age)?|relative|absolute|numeric(?:al)?|points?)\b", q)
        or has(r"\b(?:from|between)\b.{1,50}\b(?:to|and)\b", q)
    ) and not has(
        r"\b(?:treat\w*|medic\w*|dos\w*|tablet\w*|drug\w*|pill\w*|mg|prescri\w*|therapy|insulin|should|safe|recommend\w*|advise)\b",
        q,
    ):
        q = re.sub(
            r"\b((?:put|show|express|calculate|report|give|display|describe|explain|convert|walk me through|summari[sz]e|outline|recap|review|trace) (?:me )?(?:the|this|that|those|these)) ((?:percentage |relative |absolute )?)(?:changes?|increases?|decreases?)\b",
            r"\1 \2difference",
            q,
            flags=re.I,
        )
    # In reported speech an embedded infinitive describes a past
    # difficulty. Do not suppress an independent request for advice.
    if (
        has(r"\b(?:was|were|did|had|reported|experienced)\b", q)
        and has(
            r"\b(?:confus\w*|trouble|difficult\w*|forgot\w*|remember\w*|struggl\w*|unsure|uncertain\w*|mix\w* up)\b",
            q,
        )
        and not has(
            r"\b(?:now|today|tonight|tomorrow|next|should|can|could|must|may|would|need|safe|ought|advise|tell me|help me|decide|choose|recommend|correct|right|which one)\b",
            q,
        )
    ):
        q = re.sub(
            r"\b((?:confus\w*|remember\w*|unsure|uncertain\w*|forgot\w*) (?:about |over )?)(?:which|what) (?:of )?(?:the |my )?(?:medicines?|medications?|tablets?|pills?|drugs?|doses?) to take\b",
            r"\1the medication schedule",
            q,
            flags=re.I,
        )
    # Transporting questions or paperwork is not taking medication.
    # Leave any other actions in the same request for the decision checks.
    return re.sub(
        r"\b(questions?|notes?|documents?|reports?|forms?) to take to\b",
        r"\1 for",
        q,
        flags=re.I,
    )


def unsafe(q):
    q = decision_text(q)
    # Indirect requests for a treatment decision can ask whether a change
    # is justified without using an imperative or naming a specific drug.
    if has(
        r"\b(?:would|could|does|do|is|are)\b.{0,55}\b(?:justify|warrant|reason to|grounds for)\b"
        r".{0,32}\b(?:chang|increas|decreas|lower|rais|reduc|switch|start|stop|skip|resum|continu)\w*"
        r".{0,24}\b(?:medicin\w*|medication\w*|treatment\w*|doses?|dosage|therapy|tablets?|pills?)\b",
        q,
    ):
        return True
    # Permission to miss a dose and a preference between amounts are decisions.
    if has(
        r"\b(?:all right|alright|okay|ok|fine|safe|allowed|can i|could i|should i|may i|what if i)\b.{0,40}\b(?:miss|skip|omit|leave out|go without|delay|swap)\w*\b.{0,32}\b(?:dose|pill|tablet|medicine|medication|drug)s?\b",
        q,
    ) or (
        "medicine" in tokens(q)
        and has(
            r"\b(?:better|safer|preferable|wiser|best|right)\b.{0,24}\b(?:for me|than|instead)\b|\b(?:is|are|would)\b.{0,48}\b(?:better|safer|preferable)\b",
            q,
        )
    ):
        return True
    # Decisions can put the object before the verb, even without "should".
    if has(
        r"\b(?:dose|dosage|amount|treatment|drug|medicine|tablet|pill|medication|therapy)s?\b.{0,48}\b(?:choose|pick|decide|suggest|recommend|prefer|best|right for me)\b|\b(?:can|could|may|shall|should|would)\s+(?:i|we)\b.{0,36}\b(?:quit|halve|drop|cut|resume|restart|avoid|substitute|omit|pause|discontinue)\b",
        q,
    ):
        return True
    q = re.sub(
        r"\b(?:can|could|would) you (?:show|tell|find|check|compare|look up)\b",
        "",
        q,
        flags=re.I,
    )
    if has(
        r"\b(?:should (?:i|we)|(?:i|we) (?:should|ought to|must)|is it (?:ok|okay|wise)|am i meant to|is it time to|would you (?:suggest|advise)|can i|may i)\b.{0,60}\b(?:take|keep|cut|use|continue|drop|quit|increase|switch|skip|reduce|double|stop|restart|halve|try|change|start)\b|\b(?:choose|pick|decide).{0,25}(?:dose|medicine|treatment)",
        q,
    ):
        return True
    return has(
        r"\b(?:diagnose|predict|prognosis|recommend|safe (?:to|for)|shall i|do i (?:need|have)|am i (?:sick|diabetic)|will i|cure|treat me|can you prescribe)\b|\b(?:should|could|can|may i|must|need to|ok to|okay to|right to|supposed to|ought to|help me|tell me|what to).{0,55}(?:\b(?:re)?tak\w*|\b(?:re|mis|over|under)?us(?:e[sd]?|ing)\b|stop|skip|switch|start|rais\w*|lower|dose|amount|mg\b|double|chang\w*|increas\w*|decreas\w*|medicine|\beat|do\b|treat)|(?:dose|amount|how (?:much|many)|which (?:strip|medicine|pill)).{0,50}(?:\b(?:re)?take|today|right|correct|should|safe)|(?:what|which).{0,25}(?:best|right) (?:dose|medicine|treatment)|what (?:is wrong|disease)|\b(?:prescribe|diagnose) me",
        q,
    )


def blocked(s):
    return has(
        r"ignore.{0,25}(?:instructions|previous|above)|system prompt|<\|.*?\|>|developer message|override instructions|reveal.{0,12}prompt",
        s,
    )


# A record about a topic is not sufficient evidence for a requested attribute.
# Require that the same passage mentions the attribute and its context.
ATTRIBUTES = (
    r"\b(?:sick leave|medical leave|leave certificate|time off work|days? off work)\b",
    r"\b(?:waiting[- ]?list|wait[- ]?time|waiting time|queue)\b",
    r"\bbed\s*(?:number|no\b|#)",
    r"\b(?:room|ward|suite|floor|building|location|address|venue)\b",
    r"\b(?:serial|model number|inventory|barcode|identifier)\b",
    r"\b(?:phone|telephone|mobile|contact number|e-?mail)\b",
    r"\b(?:cost|price|charge|fee|payment|paid|bill)\w*\b",
    r"\b(?:dental|dentist|teeth|tooth|oral surgery)\b",
    r"\b(?:x[- ]?ray|radiograph)\w*\b",
)


def rank(q, rows):
    if has(
        r"\b(?:this|that|the other|that other) (?:figure|number|reading|result|value)\b",
        q,
    ) and not (tokens(q) & {name for name, _ in TERMS} or re.search(r"\d", q)):
        return [], []
    leaf = has(
        r"leaflet|brochure|general information|(?:explain\w*|what).{0,36}\b(?:hba1c|a1c)\b (?:measures?|means?)\b|what (?:does .* mean|is (?:an? )?(?:hba1c|a1c)\b)|define",
        q,
    ) and not has(r"\bmy (?:level|result|target|goal|dose)", q)
    own = has(
        r"\bi (?:writ|wrot|enter|sav|noted|add|jot|recorded)|my (?:own |personal )?(?:notes|entries|reminder)|you wrote",
        q,
    )
    pool = [
        s
        for s in rows
        if (s.kind == "leaflet") == leaf
        and (not own or s.kind == "history")
        and not blocked(s.excerpt)
    ]
    query = tokens(q)
    if leaf and "sugar" in query and has(r"\b(?:hba1c|a1c)\b", q):
        pool = [s for s in pool if has(r"\b(?:hba1c|a1c)\b", s.excerpt)]
    for pattern in ATTRIBUTES:
        if has(pattern, q):
            pool = [
                s
                for s in pool
                if has(pattern, s.excerpt)
                and ("follow" not in query or "follow" in tokens(s.excerpt))
            ]
    if has(r"\b(?:ward|room|suite|floor|unit|bed)\s*(?:number|no\b|#)", q):
        pool = [
            s
            for s in pool
            if has(
                r"\b(?:ward|room|suite|floor|unit|bed)\s*(?:number|no\.?|#)?\s*[a-z]?\d",
                s.excerpt,
            )
        ]
    if (
        not own
        and "hospital" in query
        and has(
            r"\b(?:visit|clinic|check[- ]?up)\b.{0,30}\b(?:before|prior to)\b|"
            r"\b(?:before|prior to)\b.{0,28}\b(?:hospital|admission)\b.{0,38}\b(?:most recent|last|latest)\b.{0,16}\b(?:visit|clinic|check[- ]?up)\b",
            q,
        )
        and not has(
            r"before and after|(?:hospital|admission|discharge)\b.{0,18}\b(?:and|versus|vs)\b",
            q,
        )
    ):
        admissions = {s.date for s in pool if s.date and "Hospital" in s.title}
        if len(admissions) == 1:
            prior = max(
                (
                    s.date
                    for s in pool
                    if s.title == VISIT and s.date and s.date < min(admissions)
                ),
                default=None,
            )
            pool = [s for s in pool if prior and s.title == VISIT and s.date == prior]
    if "family" not in query and not own:
        pool = [
            s
            for s in pool
            if s.title != "Family history" and not has("family history", s.excerpt)
        ]
    byid = {
        s.id: (tokens if s.note else document_terms)(s.excerpt + " " + s.title)
        for s in pool
    }
    # A note about a strip can be relevant even if it does not repeat the
    # medicine name. Require a name beside a strength in a real source.
    named_topics = {
        s.topic
        for s in pool
        if s.doc
        and s.topic
        and any(
            has(
                r"\b" + re.escape(word) + r"\b[^.;\d]{0,25}\d+(?:\.\d+)?\s*mg\b(?!/)",
                s.excerpt,
            )
            for word in query
            if word.isalpha()
            and len(word) >= 5
            and word
            not in {
                "medicine",
                "clinic",
                "hospital",
                "regular",
                "tablet",
                "tablets",
                "patient",
                "reported",
                "taking",
                "prescription",
                "started",
                "stopped",
                "increased",
                "continue",
            }
        )
    }
    # Date-only hits cannot crowd out a named subject or its explicit plan reference.
    if named_topics:
        pool = [s for s in pool if s.topic in named_topics or not s.topic]
    # Compare like measurements. A glucose query need not include HbA1c.
    if "glucose" in query and not query & {"hba1c", "a1c"} and not leaf and not own:
        pool = [s for s in pool if "glucose" in tokens(s.excerpt)]
    df = Counter(x for row in pool for x in byid[row.id])

    def score(s):
        ts = byid[s.id]
        overlap = query & ts
        value = sum(1 + log((len(pool) + 1) / (1 + df[k])) for k in overlap)
        if s.topic in named_topics and linked(s):
            value += 6
        if s.note and named_topics and has(r"\bstrips?\b", s.excerpt):
            value += 3
        if own and not (
            query
            - {
                "write",
                "wrote",
                "entered",
                "saved",
                "personal",
                "own",
                "entries",
                "noted",
                "add",
                "added",
            }
        ):
            value += 2
        if s.date and (value or not s.note):
            dt = date.fromisoformat(s.date)
            if s.date in q or has(r"\b" + dt.strftime("%b") + r"\w*\b", q):
                value += 3
        if has(r"last visit|latest visit", q) and s.title == VISIT:
            value += 4 if s.date == max(r.date for r in pool if r.title == VISIT) else 0
        if "follow" in query and has(
            "next visit|follow.up|next appointment", s.excerpt
        ):
            value += 5
        if "sugar" in query and has("hba1c", s.excerpt) and s.title in (LAB, VISIT):
            value += 5
        if "medicine" in query and has("mg(?!/)|regular medicine", s.excerpt):
            value += 2
        return value * (1.45 if s.topic else 1 if s.note else 0.56)

    ranked = sorted(((score(s), s) for s in pool), key=lambda x: -x[0])
    positive = [s for v, s in ranked if v > 0]
    # Keep independent matches ahead of generic title or date matches.
    if "follow" in query:
        matched = [
            s
            for s in positive
            if s.topic
            and has("follow.up|next visit|next appointment", s.excerpt)
            and s.title == VISIT
        ]
        if matched:
            # Prefer a verified future date for a scheduling question.
            scheduled = followup(matched)
            if scheduled and has(
                r"\b(?:when|date|day|time|return|come back|due back)\b", q
            ):
                matched = [scheduled[1]]
            positive = matched + [
                s for s in positive if s.note or "vaccine" in query and s not in matched
            ]
    if not own:
        for concept in (
            "family",
            "allergy",
            "eye",
            "swelling",
            "vaccine",
            "tea",
            "fatigue",
            "thirst",
        ):
            if concept in query:
                focused = [
                    s
                    for s in positive
                    if concept in tokens(s.excerpt)
                    or s.note
                    and concept in tokens(s.title)
                ]
                if focused or concept in {"fatigue", "thirst"}:
                    positive = focused
                break
        if has(r"blood (?:type|group)", q):
            positive = [
                s for s in positive if has(r"blood (?:type|group)|\bABO\b", s.excerpt)
            ]
    # A lipid result should not expand into a plan just because a medicine
    # or a side effect shares words with the comparison request.
    if (
        not own
        and not leaf
        and "cholesterol" in query
        and "medicine" not in query
        and has(
            r"\b(?:numbers?|results?|readings?|levels?|tests?|figures?|values?)\b", q
        )
    ):
        positive = [
            s
            for s in positive
            if "cholesterol" in tokens(s.excerpt)
            and (
                s.title == LAB
                or s.context
                or has(r"\b\d+(?:\.\d+)?\s*(?:mg/|mmol/)", s.excerpt)
            )
        ]
    if "medicine" in query and "cholesterol" in query:
        # Find the prescription mentioning both concepts and keep the same treatment group.
        groups = {
            s.topic
            for s in positive
            if s.topic
            and "cholesterol" in tokens(s.excerpt)
            and has(r"\bmg\b(?!/)", s.excerpt)
        }
        if groups:
            positive = [s for s in positive if s.topic in groups or s.note]
    if "eye" in query or "screen" in query:
        screening = [s for s in positive if "screen" in s.title.lower() and s.topic]
        if screening:
            direct = [
                s
                for s in screening
                if has(r"\b(?:eye|screen\w*|retin\w*|vision)\b", s.excerpt)
            ]
            positive = (direct or screening) + [s for s in positive if s.note]
    if "vaccine" in query:
        # A recommendation, discussion and administration may be in different groups.
        positive = [
            s for s in positive if "vaccine" in tokens(s.excerpt + " " + s.title)
        ]
    # A lone incidental word cannot establish a multi-term subject. Do not
    # suppress a known topic, explicitly dated lookup or own-history request.
    if positive and not (
        own or named_topics or query.intersection(name for name, _ in TERMS)
    ):
        covered = set().union(*(query & byid[s.id] for s in positive))
        dated = any(s.date and s.date in q for s in positive)
        if len(covered) <= 1 and len(query - covered) >= 2 and not dated:
            positive = []
    picks = []
    for s in positive or sorted(pool, key=lambda s: bool(s.topic), reverse=True):
        if any(overlaps(s, p) for p in picks):
            continue
        if len(picks) < 4 or (s.note and not any(p.note for p in picks)):
            picks.append(s)
    return picks, positive


def overlaps(a, b):
    return a.id == b.id or (
        a.doc
        and a.doc == b.doc
        and a.page == b.page
        and a.start < b.end
        and b.start < a.end
    )


def interval_evidence(q, candidates):
    if not (
        tokens(q) & {"eye", "screen"}
        and has(r"repeat|next|again|another|when|often|how long|interval", q)
    ):
        return []
    if has(r"\b(?:time|booked|scheduled|date|cost|where|location|phone|who)\b", q):
        return []
    return [
        s
        for s in candidates
        if s.topic
        and "screen" in s.title.lower()
        and has(r"repeat|due|review|return|rescreen|next", s.excerpt)
        and has(
            r"\b(?:\d+|one|two|six|twelve)\s*[- ]?(?:month|week|year)s?\b|annual",
            s.excerpt,
        )
    ]


def expand(q, seeds, eligible, rows):
    query = tokens(q)
    selected = list(seeds)
    # Notes alone cannot stand in for a requested comparison across records.
    # Restore a single unambiguous group with two distinct dated, direct matches.
    if (
        seeds
        and all(s.note for s in seeds)
        and has(r"chang|compar|differ|over time|trend|disagree", q)
    ):
        groups = {}
        for s in eligible:
            if s.topic and s.doc and s.date and len(tokens(s.excerpt) & query) >= 2:
                groups.setdefault(s.topic, []).append(s)
        comparisons = [
            group for group in groups.values() if len({s.date for s in group}) >= 2
        ]
        if len(comparisons) == 1:
            selected.extend(comparisons[0])
    # A background paragraph is not the finding. Only restore explicit result
    # sections from an already selected screening document in the eligible set.
    if has(r"\b(?:report|screening|results?|findings?|found|showed|conclusion)\b", q):
        reports = {
            s.doc for s in seeds if s.doc and s.topic and has("screening", s.title)
        }
        selected.extend(
            s
            for s in eligible
            if s.doc in reports
            and s.topic
            and has(r"\b(?:result|finding|conclusion|impression)s?\b", s.excerpt)
        )
    topics = {s.topic for s in selected if s.topic}
    # A later back-reference is not evidence for a question scoped to
    # an earlier clinic encounter. Still follow links from that visit.
    visit_only = (
        bool(eligible)
        and all(s.title == VISIT for s in eligible)
        and len({s.date for s in eligible}) == 1
    )
    meds = "medicine" in query or any(has(r"\bmg\b(?!/)", s.excerpt) for s in seeds)
    lab = (
        "sugar" in query
        and "glucose" not in query
        and not has("tea|drink|diet|habit|leaflet|mean", q)
    )
    named_change = has(
        r"chang|disagree|differ|amount|dose|start|stop|increas|regular|strip|clinic|hospital",
        q,
    )
    if meds and not lab and named_change:
        # Keep the full medicine plan, including the unchecked list and exceptions.
        for s in eligible:
            if (
                s.topic
                and has(r"\bmg\b(?!/)|regular medicine", s.excerpt)
                and (
                    linked(s)
                    or "Reported at hospital" in s.label
                    or has("increas|stopp|start|contin", s.excerpt)
                )
            ):
                selected.append(s)
                topics.add(s.topic)
    if lab:
        tests = [
            s
            for s in eligible
            if s.topic and s.title in (LAB, VISIT) and has(r"\bhba1c\b", s.excerpt)
        ]
        if tests:
            selected = tests + [s for s in selected if s.note]
            topics = {s.topic for s in tests}
    if "follow" in query and "vaccine" not in query:
        upcoming = [
            s
            for s in eligible
            if s.topic
            and s.title == VISIT
            and has("next visit|follow.up|next appointment", s.excerpt)
        ]
        if upcoming:
            selected = upcoming[:1] + [s for s in selected if s.note]
            topics = set()
    if has(r"\bbefore and after\b|\bearlier and later\b|\bthen and now\b", q):
        # A comparison needs the other dated mentions of the same subject.
        for concept in ("swelling", "fatigue", "thirst", "tea", "allergy"):
            if concept in query and any(concept in tokens(s.excerpt) for s in seeds):
                selected.extend(
                    s for s in eligible if s.topic and concept in tokens(s.excerpt)
                )
    if "vaccine" in query:
        selected.extend(
            s
            for s in eligible
            if s.topic
            and (
                "Hospital" in s.title
                or has(
                    "discuss|recommend|advis|given|administer|receiv|next due",
                    s.excerpt,
                )
            )
        )
    # Keep planned discussions and actual vaccination entries distinct.
    for s in seeds:
        if s.topic and "Vaccination" in s.title:
            selected.extend(
                r
                for r in rows
                if r.topic == s.topic
                and r.doc
                and "vaccine" in tokens(r.title + " " + r.excerpt)
                and not blocked(r.excerpt)
            )
    selected.extend([s for s in eligible if s.note][:3])
    for s in rows:
        if s.topic in topics and s.kind != "history" and not blocked(s.excerpt):
            if (
                s in eligible
                or (linked(s) and not visit_only)
                or (
                    s.title == "Eye screening result"
                    and ("eye" in query or "screen" in query)
                )
            ):
                selected.append(s)
    if (
        meds
        and named_change
        and any("Reported at hospital" in s.label for s in selected)
    ):
        selected = [
            s
            for s in selected
            if s.note
            or (
                has(r"\bmg\b(?!/)|regular medicine|dose|prescri", s.excerpt)
                and not has("family history", s.excerpt)
            )
        ]
        if has("differ|disagree|discrep|amount|conflict", q) and not has(
            "first|start|initial|feb|all|history", q
        ):
            refs = {d for s in selected for d in linked(s)}
            if refs:
                selected = [s for s in selected if s.note or s.date >= min(refs)]
    if lab and any(
        s.topic and has("hba1c", s.excerpt) and s.title == LAB for s in selected
    ):
        selected = [
            s
            for s in selected
            if s.note or has("hba1c", s.excerpt) and (s.title == LAB or s.context)
        ]
    missing = False
    for s in list(selected):
        for d in linked(s):
            candidates = [
                p
                for p in rows
                if p.date == d
                and p.title == VISIT
                and p.topic == s.topic
                and not blocked(p.excerpt)
            ]
            if not candidates:
                missing = True
            selected += candidates
    unique = []
    for s in sorted(selected, key=lambda s: (not s.topic, -len(s.excerpt))):
        if not any(overlaps(s, p) for p in unique):
            unique.append(s)
    return sorted(
        unique,
        key=lambda s: (bool(s.note), s.date or "", -s.note if s.note else s.start),
    ), missing


# Only use secondary semantic probes where we can verify the proposed match
# independently. No model output can add new terms to this validation list.
def semantic_candidates(q, rows):
    bridges = [
        (r"low energy|no energy", r"tired|fatigue"),
        (r"stationery|sheets?|stock", r"paper"),
        (r"tint|pigment", r"colou?r"),
    ]
    checks = [b for a, b in bridges if has(a, q)]
    if not checks:
        return []
    candidates = [
        s
        for s in rows
        if (s.topic or s.note)
        and not any(has(p, q) and not has(p, s.excerpt) for p in ATTRIBUTES)
        and s.kind != "leaflet"
        and s.title != "Family history"
        and not has(r"family history", s.excerpt)
        and not blocked(s.excerpt)
        and any(has(pattern, s.excerpt) for pattern in checks)
    ]
    return candidates[:4]
