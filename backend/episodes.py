"""Build a compact, attributed set of observations for a conversation."""

import re
from datetime import date

from .narration import instruction
from .passages import FAMILY
from .reader import has, keys, month, months, safe
from .retrieval import decision_text

PRESENTATION = r"^(?:reason for (?:visit|admission)|why (?:he|she|they|the patient) (?:came in|presented)|presenting complaints?|history|symptoms|clinical history|history of present illness|complaints?|presentation|subjective)$"
OBSERVATION = r"^(?:assessment|diagnos[ie]s|impression|findings|clinical course|hospital stay|progress|checks? today)$"
SYNOPSIS = r"\b(?:summari[sz]\w*|overview|recap|summary|main points?|everything|over that period|(?:walk|talk|take) me through|(?:full|detailed|complete) (?:account|picture|description))\b"
FIRST = r"\b(?:first|initial|earliest|original)\b(?! (?:few |several |\d+ )?(?:hours?|days?|weeks?|months?|years?|doses?)\b)"
LAST = r"\b(?:final|latest|most recent|last (?:(?:clinic|hospital|medical|outpatient) )?(?:appointment|visit|check|entry|note|record|consultation))\b"
BROAD = r"\b(?:symptoms?|experienc\w*|feel\w*|noticed?|improv\w*|wors\w*|recover\w*|bother\w*|problems?|complaints?|warn\w*|effects?|settled|better|worse)\b"
FOLLOW = r"\b(?:it|that|those|these|this|them|other|also|there|same|then|still|again|later|earlier|during|since|return\w*|recent|final|when|overnight)\b"
PROGRESS = r"\b(?:less|better|improv\w*|resolved|recover\w*|settled|well|controlled|no longer)\b"
CAUSAL = r"\b(?:caus\w*|responsible|due to|prove\w*|blame|attribut\w*)\b"
CONTEXT = r"\b(?:instruction\w*|advice|warn\w*|precaution\w*|restriction\w*|expect\w*|allowed|permitted|could I|should I)\b"
PREPARE = r"\b(?:prepare|bring|suggest|draft|write|ask|useful)\b.{0,60}\bquestions?\b|\bquestions?\b.{0,45}\b(?:ask|bring|appointment|visit)\b"


def preparation(q):
    q = decision_text(q)
    return bool(
        has(PREPARE, q)
        and not has(
            r"\b(?:diagnose|safe|stop|take|dose|prescribe|should I|treat\w*|recommend)\b",
            q,
        )
    )


def eligible(g):
    s = g.first
    return (
        s.kind == "document"
        and s.date
        and not s.is_heading
        and not s.cells
        and s.section
        and all(safe(r) for r in g.rows)
        and 8 <= len(g.text) <= 380
        and not has(FAMILY, s.section + " " + g.text)
        and not has(
            r"^(?:patient|name|date|age|signed|discharged by|reported by|requested by|ordered by|prepared by|reviewed by|sample\b|doctor|address|contact details)\b|@|\b(?:synthetic|confidential|page \d|mg\b|tablet[s]?\b|mg/dl|mmhg|units? daily|prescri\w*)",
            g.text,
        )
        and not has(
            r"\b(?:medicin\w*|medication|dose|allerg\w*|prescri\w*|supply|personal details|demographics)\b",
            s.section,
        )
    )


def stamp(g):
    return date.fromisoformat(g.first.date).strftime("%B %Y")


def unique(events):
    return list(dict.fromkeys(events))


def pack(data, selector, pool, turns):
    q = data.question
    valid = [g for g in pool if eligible(g)]
    if (
        not valid
        or has(FAMILY, q)
        or has(r"\b(?:parents|siblings|relatives)\b", q)
        or has(
            r"\b(?:test values?|how (?:much|many) (?:more|less|fewer|longer|shorter|higher|lower)|by how much|numerical difference|calcula\w*|reference|percentage|results? higher|my notes?|my history|appointment date|dose|dosage|how many (?:pills|tablets))\b",
            q,
        )
    ):
        return []
    # Apply source scope before ranking or following earlier evidence. A
    # direction in a plan cannot establish a reported experience.
    from .context_plan import named_encounter, spans_visits

    if not (
        months(q) or spans_visits(q) or preparation(q) or has(FIRST, q) or has(LAST, q)
    ):
        encounter = named_encounter(q, valid)
        if encounter:
            valid = [g for g in valid if (g.first.doc, g.first.date) == encounter]
    history_request = (
        has(r"\b(?:i|me|my)\b", q)
        and has(
            r"\b(?:was|were|had|did|felt|reported|described|noticed|experienced|happened)\b",
            q,
        )
        and not has(CONTEXT, q)
        and not has(
            r"\b(?:told|asked|given|recommended|advi\w*|warn\w*|instructions?|guidance|plan|supposed|should|must|allowed|prescri\w*|next|avoid|help|seek)\b",
            q,
        )
    )
    if history_request:
        valid = [g for g in valid if not instruction(g)]
        if not valid:
            return []
    prior = unique(g for turn in turns[-2:] for g in turn if g in valid)
    last = [g for g in (turns[-1] if turns else []) if g in valid]
    prior = last or prior
    if last and not months(q):
        bounds = sorted({g.first.date for g in last})
        if len(bounds) == 2 and has(
            r"\b(?:earlier|later|former|latter) (?:note|report|visit|appointment)\b", q
        ):
            index = int(bool(has(r"\b(?:later|latter)\b", q)))
            prior = [g for g in last if g.first.date == bounds[index]]
    request = keys(q)
    # Conjunctions and comparison language are not topic identifiers.
    content = request - keys(
        "and but or with after before during without about above below improved better worse changed more less"
    )
    overlap = [g for g in prior if len(content & keys(g.text)) >= 2]
    follow = bool(
        prior
        and (
            has(FOLLOW, q)
            or has(BROAD, q)
            or has(CAUSAL, q)
            or has(SYNOPSIS, q)
            or overlap
            or len(request) < 3
        )
    )
    overview = has(SYNOPSIS, q)
    calendar = months(q)
    visits = sorted(
        {
            g.first.date
            for g in valid
            if has(r"\b(?:clinic|visit|outpatient|consultation)\b", g.first.title)
        }
    )
    first = bool(
        visits
        and has(FIRST, q)
        and (not follow or has(r"\b(?:visit|appointment|clinic|consultation)\b", q))
    )
    latest = bool(visits and has(LAST, q))
    personal = (
        not turns
        and has(r"\b(?:my|i|me)\b", q)
        and not has(
            r"\b(?:why|if|cause\w*|prove|mean|recommend\w*|instructions?|advi\w*|should|safe|diagnos\w*|allerg\w*|age|name|current\w*|today|now|last|latest|range|dose|prescri\w*|medicin\w*|drugs?|compare|difference|change\w*|hours?|days?|results?|tests?|levels?|pressure|between|higher|lower|before and after|ever|never)\b",
            q,
        )
    )
    if not (
        personal
        or overview
        or (
            len(calendar) >= 2
            and has(r"\b(?:compar\w*|differ\w*|chang\w*|same|between|from)\b", q)
        )
        or follow
        or first
        or latest
        or has(BROAD, q)
        or has(CONTEXT, q)
        or has(r"\b(?:both|either|symptom\w*)\b", q)
        or preparation(q)
    ):
        return []
    if preparation(q):
        return unique(g for turn in reversed(turns) for g in turn if g in valid)[:7]
    scores = selector.vectors.search(q, pool)
    if not scores:
        return []
    dense = dict(scores)

    def rank(g):
        matches = request & keys(g.text)
        return dense.get(g, 0) + min(0.32, len(matches) * 0.11)

    valid.sort(key=rank, reverse=True)

    def ordered(group):
        return sorted(group, key=lambda g: (g.first.date, g.first.page, g.first.start))

    def clinical(g):
        return has(PRESENTATION, g.first.section)

    def observations(group):
        return [
            g
            for g in ordered(group)
            if clinical(g)
            and not has(r"^(?:planned review|no |denies |normal |none)", g.text)
            and not instruction(g)
        ]

    def guidance(group):
        if not group:
            return []
        if has(r"\b(?:contrast|difference|compare|both|summary|all)\b", q):
            return ordered(group)[:6]
        # Expected effects and their duration belong to possibility statements,
        # not the next scheduled action. Keep conditions in the same section.
        effects = [g for g in group if has(r"\b(?:may|might|could)\b", g.text)]
        headings = [g for g in group if len(keys(g.first.section) & request) >= 2]
        if headings:
            anchor = max(headings, key=rank)
        elif effects and has(
            r"\b(?:experience|might|expect\w*|effects?|last|duration)\b", q
        ):
            anchor = max(effects, key=rank)
        else:
            anchor = max(group, key=rank)
        # Carry adjacent conditions and their antecedents as a unit.
        return ordered([g for g in group if g.first.section == anchor.first.section])[
            :5
        ]

    if first and latest and not calendar:
        dated = [g for g in valid if g.first.date in {visits[0], visits[-1]}]
    elif first or latest or calendar:
        dated = [
            g
            for g in valid
            if (
                month(g.first) in calendar
                if calendar
                else g.first.date == visits[-1 if latest else 0]
            )
        ]
    else:
        dated = valid
    if not dated:
        return []
    # Historical self-reports can be indexed by a verb or descriptor,
    # not just a diagnosis or a measured value. Require independent support
    # from the dated text and the semantic index before using this shortcut.
    if personal and not overview and not latest and len(calendar) <= 1:
        topic = content - keys(
            "kind something appointment visit feeling noticed experiencing health problem reported clinic hospital"
        )

        def matches(g):
            words = keys(g.text)
            return {
                k
                for k in topic
                if k in words
                or any(
                    (
                        k + "s" == w
                        or w + "s" == k
                        or (
                            min(len(k), len(w)) >= 5
                            and (k.startswith(w) or w.startswith(k))
                        )
                    )
                    for w in words
                )
            }

        observations_by_topic = [
            g
            for g in dated
            if (
                clinical(g)
                or has(
                    r"^(?:social history|habits|lifestyle|daily habits)$",
                    g.first.section,
                )
            )
            and not instruction(g)
            and matches(g)
            and not has(
                r"\b(?:risk|advised|plan|possible|likely|suspected|may|might|unless|if)\b",
                g.text,
            )
        ]
        evidence = [g for g in observations_by_topic if dense.get(g, 0) >= 0.26]
        # For concurrent observations, intersect topics by document. A short
        # negative often scores far below the positive presenting complaint.
        if has(r"\b(?:when|while|alongside|at the same time|together with)\b", q):
            candidates = {}
            for g in observations_by_topic:
                candidates.setdefault(g.first.doc, []).append(g)
            joint = []
            for group in candidates.values():
                covered = set().union(*(matches(g) for g in group))
                if any(g in evidence for g in group) and len(covered) > max(
                    len(matches(g)) for g in group
                ):
                    joint.append(group)
            if len(joint) > 1:
                # A condition in the temporal clause identifies the episode.
                # Never treat an explicit denial as its affirmative occurrence.
                clause = re.split(
                    r"\b(?:when|while|alongside|together with)\b", q, flags=re.I
                )[-1]
                if not has(r"\b(?:no|never|not|without)\b", clause):
                    anchors = keys(clause)
                    joint = [
                        group
                        for group in joint
                        if any(
                            matches(g) & anchors
                            and not has(
                                r"\b(?:no|not|never|without|denies|denied)\b", g.text
                            )
                            for g in group
                        )
                    ]
            if len(joint) == 1 and len(joint[0]) <= 4:
                return ordered(joint[0])
        if evidence:
            lead = max(evidence, key=lambda g: (len(matches(g)), rank(g)))
            distinct = matches(lead)
            related = [
                g
                for g in evidence
                if g.first.doc == lead.first.doc and matches(g) - distinct
            ]
            if (len(distinct) >= 2 or related or len(evidence) == 1 or first) and not (
                len(evidence) > 1
                and any(
                    g.first.doc != lead.first.doc and matches(g) == distinct
                    for g in evidence
                )
            ):
                return ordered([lead] + related[:2])
        if not (first or has(BROAD, q) or has(CONTEXT, q)):
            return []
    # Retrieve the subject separately in each requested month. A high score
    # on one date must not crowd out an explicit negative on another.
    if len(calendar) >= 2:
        topic = content - keys(
            "compare compared between change clinic report consultation recorded mention symptoms feeling felt noticed problems appointments early later summary results readings"
        )

        def about(g):
            words = keys(g.text)
            return any(
                len(k) >= 4
                and (
                    k in words
                    or len(k) >= 5
                    and any(
                        len(w) >= 5 and (w.startswith(k) or k.startswith(w))
                        for w in words
                    )
                )
                for k in topic
            )

        anchors = []
        for m in calendar:
            options = [
                g
                for g in dated
                if month(g.first) == m
                and clinical(g)
                and about(g)
                and not instruction(g)
            ]
            if not options or len({g.first.date for g in options}) != 1:
                break
            # Refuse to infer continuity across conflicting dates or
            # duplicate records. A longer detail cannot override a denial.
            if len({g.first.doc for g in options}) > 1:
                break
            anchors.append(options[0])
        if len(anchors) == len(calendar):
            # Keep adjacent detail with its antecedent when it repeats
            # the subject, but don't add unrelated findings in the note.
            context = []
            ignore = keys(
                "with more less than without about before after during increased decreased"
            )
            for anchor in anchors:
                neighbors = ordered(
                    [
                        v
                        for v in dated
                        if v.first.doc == anchor.first.doc and clinical(v)
                    ]
                )
                idx = neighbors.index(anchor)
                if idx + 1 < len(neighbors):
                    other = neighbors[idx + 1]
                    if not instruction(other) and any(
                        len(k) > 4
                        for k in (
                            keys(" ".join(anchor.text.split()[:3]))
                            & keys(" ".join(other.text.split()[:3]))
                        )
                        - ignore
                    ):
                        context.append(other)
            return ordered(unique(anchors + context))[:8]
    # Summaries are balanced across dates and sections. They never infer
    # persistence, recovery or causation from missing follow-up entries.
    if (
        follow
        and not calendar
        and not latest
        and any(instruction(g) for g in prior)
        and (
            valid[0].first.doc in {p.first.doc for p in prior} or rank(valid[0]) < 0.55
        )
    ):
        neighboring = [
            g
            for g in ordered(valid)
            if g.first.doc in {v.first.doc for v in prior}
            and (
                instruction(g)
                or has(r"\b(?:may|might|until|unless|should|could|must)\b", g.text)
            )
        ]
        return guidance(unique(neighboring))
    # A narrowing follow-up may name just one detail of a long summary.
    # Require the distinguishing term in live evidence, not in the history.
    if follow and not calendar and not latest and not first and not overview:
        detail = content - keys(
            "which symptoms what reported experiencing documented visit symptom problems early initial later still feeling"
        )
        detail = {k for k in detail if len(k) > 3}
        tied = [g for g in prior if keys(g.text) & detail]
        if (
            tied
            and len(tied) < len(prior)
            and not any(instruction(g) for g in prior)
            and not has(CAUSAL, q)
        ):
            return tied
    if latest and not first and len(prior) > 2 and has(BROAD, q) and not overview:
        terms = set().union(*(keys(g.text) for g in prior))
        matches = [
            g
            for g in ordered(dated)
            if (clinical(g) or has(OBSERVATION, g.first.section))
            and (
                (keys(g.text) & terms)
                - {
                    "without",
                    "with",
                    "about",
                    "today",
                    "from",
                    "more",
                    "less",
                    "month",
                    "time",
                }
                or has(r"^feels? ", g.text)
            )
            and not instruction(g)
        ]
        if matches:
            return unique(matches[:5])
    wellbeing = has(
        r"\bwell[- ]?being\b|\b(?:how|what)\b.{0,40}\b(?:feel|feeling|felt|experiencing|experienced)\b",
        q,
    ) and bool(calendar or latest or first)
    subjective = bool(
        wellbeing or has(r"\b(?:symptoms?|complaints?|feel\w*|felt)\b", q)
    ) and not has(r"\b(?:diagnos\w*|assess\w*|tests?|results?|measurements?)\b", q)
    # A dated, open clinical question asks for a set of observations.
    # A specific named symptom still uses evidence ranking below.
    open_visit = (
        (calendar or first or latest)
        and has(
            r"\b(?:what|which|any)\s+(?:other\s+)?(?:symptoms?|problems?|concerns?|complaints?)\b",
            q,
        )
        and has(r"\b(?:visit|clinic|consultation|appointment|review)\b", q)
    )
    if (
        overview
        or open_visit
        or (
            subjective
            and (first or latest or len(calendar) >= 2)
            and has(r"\b(?:main|overall|compar\w*|summari[sz]\w*)\b", q)
        )
        or wellbeing
        or (
            follow
            and has(r"\b(?:which|other|any|what)\b", q)
            and has(r"\b(?:symptoms?|improv\w*|problems?)\b", q)
        )
    ):
        if not calendar and not latest and not first and prior:
            dates = {g.first.date for g in prior}
            if has(r"\b(?:period|since|progress|improv\w*)\b", q) and visits:
                dates.update(visits)
            dated = [g for g in dated if g.first.date in dates]
        by_date = sorted({g.first.date for g in dated if clinical(g)})
        if by_date:
            items = []
            for d in by_date:
                group = [g for g in dated if g.first.date == d]
                symptoms = observations(group)
                assessments = [
                    g
                    for g in ordered(group)
                    if has(OBSERVATION, g.first.section)
                    and not instruction(g)
                    and not has(r"\d+\s*%", g.text)
                ]
                if (
                    (wellbeing and prior and not first and len(by_date) == 1)
                    or (
                        len(by_date) == 1
                        and has(r"\b(?:improv\w*|better|recover\w*)\b", q)
                    )
                    or (len(by_date) > 1 and d != by_date[0])
                ):
                    changes = [
                        g
                        for g in symptoms + ([] if subjective else assessments)
                        if has(PROGRESS, g.text)
                    ]
                    items.extend(changes[:3] or symptoms[:2])
                else:
                    items.extend(symptoms[:4])
                    if not subjective and not has(r"\bexperienc\w*\b", q):
                        items.extend(assessments[:2])
            if items:
                return unique(items)[:8]
    # A named document and a new, explicit instruction keyword take
    # precedence over stale follow-up context within that document.
    if follow and not calendar and not first and not latest and not overview:
        for g in valid:
            title = keys(g.first.title)
            if not instruction(g) or len(request & title) < 2:
                continue
            new = request - title - set().union(*(keys(v.text) for v in prior))
            if new & keys(g.text) and rank(g) >= 0.36:
                return ordered(
                    [
                        v
                        for v in valid
                        if v.first.doc == g.first.doc
                        and v.first.section == g.first.section
                        and instruction(v)
                    ]
                )[:5]
    # Keep continuations in the last cited episode; only move dates on
    # explicit temporal scope or when new evidence names a different subject.
    if follow and prior:
        same = [g for g in valid if any(g.first.doc == p.first.doc for p in prior)]
        if latest or calendar:
            terms = set().union(*(keys(g.text) for g in prior))
            related = sorted(
                dated, key=lambda g: len(keys(g.text) & terms), reverse=True
            )
            matched = [g for g in related if keys(g.text) & terms and clinical(g)]
            if matched:
                return unique(matched[:2] + [g for g in prior if g in dated][:2])
        elif has(
            r"\b(?:those|these|same|earlier|later|former|latter) (?:notes?|visits?|records?|appointments?|consultations?)\b",
            q,
        ):
            # A new subject in the same records needs fresh ranking per document.
            # Search within the cited scope even when the wording has changed.
            subject = re.split(
                r"\b(?:in|at|from|during) (?:(?:those|these|the) )?(?:same |earlier |later |former |latter )?(?:notes?|visits?|records?|appointments?|consultations?)\b",
                q,
                flags=re.I,
            )[0]
            focused = (
                dict(selector.vectors.search(subject, pool) or [])
                if subject and subject != q
                else dense
            )
            scoped = []
            shortlist = []
            for doc in dict.fromkeys(g.first.doc for g in prior):
                options = [
                    g
                    for g in same
                    if g.first.doc == doc
                    and clinical(g)
                    and not instruction(g)
                    and focused.get(g, 0) >= 0.30
                ]
                if options:
                    ranked = sorted(options, key=focused.get, reverse=True)
                    scoped.append(ranked[0])
                    shortlist.extend(ranked[:3])
            # When a cited passage still ranks first on one side, offer
            # its counterpart too. A new question can concern a different
            # clause in the same sentence, missed by whole-event similarity.
            if len(scoped) == 2 and any(g in prior for g in scoped):
                shortlist = unique(
                    shortlist
                    + [g for g in prior if clinical(g) and not instruction(g)][:4]
                )
            # Rank candidate pairs jointly when independent nearest neighbours
            # might describe different topics in the two cited documents.
            if (
                len(scoped) == 2
                and len(shortlist) > 2
                and hasattr(selector, "completion")
            ):
                from .discourse import select_pair

                pair = select_pair(data, selector, shortlist)
                if pair:
                    return [shortlist[i - 1] for i in pair]
            return ordered(scoped)
        elif has(r"\b(?:other|else|additional)\b", q):
            return observations(same)[:6]
        elif same and (rank(valid[0]) < 0.68 or valid[0] in same or has(CAUSAL, q)):
            if overlap and not any(instruction(g) for g in prior):
                return sorted(overlap, key=rank, reverse=True)[:4]
            return prior[:8]
    if not follow and not calendar and not first and not latest:
        # For an undated episode prefer positive, detailed observations over
        # shorter later denials, while retaining contradictory dated evidence.
        dated = sorted(
            dated,
            key=lambda g: rank(g) - (0.19 if has(r"^no\b", g.text) else 0),
            reverse=True,
        )
    best = dated[0]
    if rank(best) < 0.36:
        return []
    # Nearby statements about the same subject can complete a timeline.
    same = [g for g in dated if g.first.doc == best.first.doc]
    if has(CONTEXT, q) or instruction(best):
        candidates = [
            g
            for g in same
            if instruction(g) or has(r"\b(?:may|might|could|until|unless)\b", g.text)
        ]
        if candidates:
            return guidance(candidates)
    tied = [
        g
        for g in dated
        if rank(g) >= rank(best) - 0.14
        and (keys(best.text) & keys(g.text))
        and (clinical(g) or has(OBSERVATION, g.first.section))
        and g.first.doc == best.first.doc
    ]
    if clinical(best) or tied:
        candidates = unique([best] + tied)
        for g in valid:
            if (
                g.first.doc in {v.first.doc for v in candidates}
                and clinical(g)
                and keys(g.text) & keys(best.text) & request
            ):
                candidates.append(g)
        return ordered(unique(candidates)[:5])
    return [best]
