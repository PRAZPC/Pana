"""Evidence-first conversation, scoped entirely to a single request."""

import calendar
import re
import uuid
from dataclasses import asdict
from datetime import date

from . import answers
from .bundles import grouped, label, render_row
from .conversation import RELATIVE, compose, findings
from .db import connection, epoch
from .direct import Brief, split_request
from .events import Event, follow_plan, paired_events
from .events import resolve as complete_event
from .model import ModelError
from .narration import forms, instruction, present
from .page_index import InvalidPage, live_sources, page_sources
from .passages import need
from .reader import (
    Hit,
    body,
    corpus,
    has,
    keys,
    live_turns,
    month,
    months,
    rank,
    recall,
    resolve,
    search,
    source_request,
    support,
)
from .retrieval import blocked
from .sufficiency import State, interpret, verify
from .synthesis import canonical, dated_predicate, generate, joined_claim
from .table_answers import compare_table

BUILD = "reader-1.2-preview"
PRICE = r"\b(?:costs?|prices?|pay(?:ing|ments?)?|paid|charges?|fees?)\b"
QUANTITY = r"\b(numbers?|readings?|figures?|values?|how many|how much)\b"
PRIOR = r"\b(before|prior|previous|earlier|last month|ago)\b"
CAUSE = r"\b(caus\w*|because|due to|attribut\w*|responsible for|why)\b"


def reply(parts, gap="", condition="", choices=(), mode="verified"):
    refs = list(dict.fromkeys(s for _, rows in parts for s in rows))
    outcome = condition or ("partial" if gap else "supported")
    heading = {
        "unknown": "Let’s narrow it down",
        "clarify": "One detail would help",
        "conflict": "The records differ",
        "partial": "What I could verify",
        "comparison": "Comparison",
    }.get(outcome, "Pana’s answer")
    a = Brief(
        heading,
        " ".join(t for t, _ in parts),
        refs,
        "partial" if condition == "conflict" else outcome,
        gap,
    ).output()
    a.update(
        parts=[dict(text=t, links=[s.id for s in rows]) for t, rows in parts],
        choices=list(choices),
        condition=outcome,
        mode=mode,
    )
    return a


def uncertain(q, ambiguous=False):
    if ambiguous:
        return reply([("Which visit or topic do you mean?", [])], condition="clarify")
    return reply(
        [
            (
                "I couldn’t find enough information to answer that. Do you remember the visit or document where it came up?",
                [],
            )
        ],
        "",
        "unknown",
    )


def clock(q, ranked, dates):
    if not has(r"\b(morning|clock|time of day|minutes? earlier|minutes? later)\b", q):
        return
    clocks = []
    for h in ranked:
        g = h.event
        found = re.findall(r"\b([01]\d|2[0-3]):([0-5]\d)\b", g.text)
        if (
            len(found) != 1
            or not h.matches
            or not g.first.date
            or (dates and month(g.first) not in dates)
            or has(r"\b(am|pm|approx\w*|around|before|after|until|by)\b", g.text)
        ):
            continue
        hr, minute = found[0]
        clocks.append((60 * int(hr) + int(minute), g, hr + ":" + minute, h.matches))
    if len(clocks) != 2:
        return
    (x, a, ta, ka), (y, b, tb, kb) = sorted(clocks, key=lambda t: t[0])
    if not ka & kb or month(a.first) == month(b.first):
        return
    left, right = [calendar.month_name[month(g.first)] for g in (a, b)]
    if x == y:
        line = f"Both were at {ta}."
    elif has(r"\blater\b", q):
        line = f"{right} was {y - x} minutes later ({tb} compared with {ta} in {left})."
    else:
        line = (
            f"{left} was {y - x} minutes earlier ({ta} compared with {tb} in {right})."
        )
    return reply([(line, a.rows + b.rows)], condition="comparison")


def duration(q, g):
    if not has(r"\b(as long|longer|shorter|same duration)\b", q):
        return
    m = has(
        r"\b(three|four|five|six|seven|eight|nine|ten|\d+)\s+days of ([^,;.]+).*?\bwith ([^,;.]+?) since (?:the )?day before ([\w -]+)",
        g.text,
    )
    if (
        not m
        or (m[1].isdigit() and int(m[1]) < 3)
        or has(r"\b(no|not|possibly|about|approximately|up to)\b", g.text)
    ):
        return
    first = re.split(r"\s+with\s+", m[2], flags=re.I)[0]
    if not (keys(first) & keys(q) and keys(m[3]) & keys(q)):
        return
    return (
        f"You had {m[1].lower()} days of {first}, while {m[3]} "
        f"started the day before {m[4].strip()}."
    )


def attributed(g, text):
    if g.first.note:
        return "In My history, you wrote “" + text + "”"
    if g.first.kind == "leaflet":
        return "The leaflet says “" + text + "”"
    return text


def applicable(q, section, text):
    """Filter attribution and laterality before comparing or drafting."""
    if not has(rf"\b({RELATIVE}|parents?|family)\b", q):
        if has(r"\bfamily history\b", section) or has(
            rf"^(?:her |his |my |the patient.s )?({RELATIVE}|parents?)\b", text
        ):
            return False
    sides = set(re.findall(r"\b(left|right)\b", q.lower()))
    if len(sides) == 1 and not has(r"\b(left|right) (?:before|after|now|away)\b", q):
        observed = set(re.findall(r"\b(left|right)\b", text.lower()))
        if observed and not sides & observed:
            return False
    return True


def structured(q, req, selector, path, ranked):
    """Keep verified calculations and field lookups after broad retrieval."""
    if q.count("?") > 1 or has(r"\b(as long|morning|clock|earlier in|where else)\b", q):
        return
    profile = {}
    result = answers.answer(q, selector, path, baseline=True, profile=profile)
    route = profile.get("resolved_by")
    if (
        route == "fields"
        and profile.get("alternatives")
        and hasattr(selector, "select")
    ):
        # The deterministic pass identifies eligible claims. Ask the local
        # selector only when it actually has a choice between verified spans.
        chosen = answers.answer(q, selector, path)
        if not chosen.get("error") and chosen["outcome"] == result["outcome"]:
            result = chosen
    if route == "ambiguous" and result["outcome"] == "clarify":
        return result
    if route == "fields" and result["outcome"] == "unknown" and not result["sources"]:
        # Preserve a specific negative lookup only if the index has no
        # matching subject. Unrecognized prose must still reach the reader.
        if not any(keys(q) and keys(q) <= h.matches for h in ranked):
            return result
    refs = result["sources"]
    if not refs or result["outcome"] not in (
        "comparison",
        "supported",
        "history",
        "partial",
    ):
        return
    if result.get("error"):
        return
    if any(
        not applicable(q, s["section"], s["excerpt"])
        or blocked(s["excerpt"])
        or has(r"^(?:patient|name|address|id|dob)\s*:", s["excerpt"])
        for s in refs
    ):
        return
    evidence = " ".join(s["excerpt"] for s in refs)
    if route in ("fields", "focused"):
        # These solvers bind an attribute to a source, including event dates
        # inside a report. A second document-month or keyword test loses it.
        if result["outcome"] == "partial" and result.get("uncertainty"):
            # A limitation is not a positive source claim. Give a verified
            # related fact its own citation and keep the limitation separate.
            details = result.get("details", [])
            if not result["lead_sources"] and len(details) == 1:
                fact = details[0]
                if fact["source"] in {s["id"] for s in refs} and fact["text"]:
                    result["parts"] = [
                        dict(text=result["lead"], links=[]),
                        dict(text=fact["text"], links=[fact["source"]]),
                    ]
                    result["lead"] = result["explanation"] = (
                        result["lead"] + " " + fact["text"]
                    )
                    result["lead_sources"] = [fact["source"]]
                    result["details"] = []
            return result
        if result["lead_sources"] and not (
            has(r"\band (?:who|where|how|why|when|what|which)\b", q)
            and len(refs) == 1
            and not result.get("details")
        ):
            return result
    if not result.get("lead_sources"):
        return
    if has(CAUSE, q) and not has(
        r"\b(because|due to|reason|cause[ds]?|as a result|so that|attributed to)\b",
        evidence,
    ):
        return
    # Reuse the existing typed verifier on immutable passages. Semantic fields
    # can have different wording to the question and still be sufficient.
    if all(s["topic"] is not None or s["note"] for s in refs):
        with connection(path) as db:
            indexed = list(answers.sources(db))
        primary = [s for s in indexed if s.id in result["lead_sources"]]
        status = verify(req, primary, indexed).state
        if (
            primary
            and status in (State.SUPPORTED, State.COMPARE)
            and (
                not req.months
                or set(req.months) <= {int(s.date[5:7]) for s in primary if s.date}
                or req.appointment
                or result.get("details")
            )
        ):
            if not has(
                r"\band (?:who|where|how|why|when|what|which)\b", q
            ) or result.get("details"):
                return result
        if (
            status == State.PARTIAL
            and result.get("partial")
            and result.get("uncertainty")
        ):
            return result
    if req.months and not set(req.months) <= {
        int(s["date"][5:7]) for s in refs if s["date"]
    }:
        return
    pieces = re.split(
        r"\band\s+(?=who|what|which|where|how|when|why|did|was|were)", q, flags=re.I
    )
    if len(pieces) > 1 and any(
        keys(part) and not keys(part) & keys(evidence) for part in pieces
    ):
        return
    # An indexed passage can support an exact answer even without a table.
    # Preserve all linked clauses and qualified detail, including a specific gap.
    if all(s["topic"] is not None or s["note"] for s in refs):
        actual = keys(evidence)
        explicit = keys(q) & set().union(*(h.matches for h in ranked))
        if result["outcome"] == "comparison" and result.get("details"):
            return result
        if result.get("details") and (req.attributes or req.subjects or req.personal):
            return result
        if req.personal and any(s["note"] for s in refs):
            return result
        if (
            explicit
            and explicit <= actual
            and not has(r"\b(why|reason|explain|how long|cause)\b", q)
        ):
            return result
    if result["outcome"] == "comparison" and (
        result.get("details") or result.get("trend")
    ):
        return result
    if result["outcome"] == "partial" and not result.get("details"):
        return
    if any(s["note"] for s in refs):
        if req.personal or req.subjects or len(refs) > 1:
            return result
        return
    if req.appointment:
        return result
    # Reject broad summaries assembled from unrelated sections or visits.
    # A higher-scoring raw match alone is not a reason to bypass retrieval.
    if not any(s["cells"] for s in refs) and not req.subjects:
        return
    if result.get("details"):
        return result
    if not keys(q) & keys(evidence):
        return
    if not any(s["cells"] or s["topic"] for s in refs) and not req.subjects:
        return
    if has(QUANTITY, q) and not re.search(r"\d", evidence):
        return
    if ranked and len(ranked[0].matches) > len(keys(evidence) & keys(q)):
        return
    return result


def plan(q, resolved, history, selector, pool, groups, rows, path, prior_sources=()):
    turns = live_turns(history, prior_sources, pool)
    if trace := recall(q, turns, rows, reply):
        trace["_recall"] = True
        return trace
    imported = bool(pool or rows)
    req = interpret(resolved)
    if not has(r"\b(?:family|parents?)\b", resolved):
        pool = [g for g in pool if applicable(resolved, g.first.section, g.text)]
        groups = [g for g in groups if applicable(resolved, g.first.section, g.text)]
        rows = [s for s in rows if applicable(resolved, s.section, s.excerpt)]
    ranked, hits = search(resolved, pool)
    dates = months(resolved)
    if has(r"\b(?:don.t|do not|can.t) (?:know|remember|recall)\b", q):
        return reply(
            [
                (
                    "You can leave that detail open and take the question to your visit.",
                    [],
                )
            ],
            condition="unknown",
        )
    if not imported:
        return answers.response(
            "unavailable",
            "There are no records to check",
            "Import documents or add an entry in My history first.",
            error="empty",
        )
    # Older dated observations cannot establish a present amount. Check active
    # self-reports before asking the user to choose between historical entries.
    if resolved == q and not dates and q.count("?") <= 1 and not has(CAUSE, q):
        current = need(req).needs_current_quantity(q) and not has(
            r"\b(first|initial|previous|last|before|earliest|compare|change|fewer|more|less)\b",
            q,
        )
        notes = [h for h in ranked if h.event.first.note and h.matches]
        if notes or current:
            own = answers.answer(q, selector, path, baseline=True)
            if (
                own["outcome"] == "history"
                and own["lead_sources"]
                and all(
                    s["note"] and any(h.event.first.id == s["id"] for h in notes)
                    for s in own["sources"]
                )
            ):
                return own
            if current and own["outcome"] == "unknown":
                return reply(
                    [
                        (
                            "I couldn’t verify a current amount. You can add the latest amount in My history or ask about a particular visit.",
                            [],
                        )
                    ],
                    condition="unknown",
                )
    if composed := compose(q, resolved, pool, ranked, reply, turns):
        if resolved == q and composed["outcome"] == "clarify":
            alternative = structured(q, req, selector, path, ranked)
            if alternative and alternative["outcome"] in ("comparison", "unknown"):
                return alternative
        return composed
    if narrative := overview(q, resolved, ranked, selector, pool):
        return narrative
    # Result summaries belong to the findings section, not to incidental
    # demographics, appointments or instructions in the same document.
    if has(r"\b(?:show|find|results?|outcome|findings)\b", q) and not has(
        r"\b(why|when|which|how|change|compare|cause|because|did I|was I)\b", q
    ):
        if summary := findings(q, pool, reply):
            return summary
    if resolved == q and (
        structured_answer := structured(q, req, selector, path, ranked)
    ):
        return structured_answer
    if (
        not keys(resolved)
        and not history
        and not req.personal
        and not has("write|wrote|history", q)
    ):
        return uncertain(q, True)
    exact = clock(resolved, ranked, dates)
    if exact:
        return exact
    # Retain the typed solvers only for an explicit structured relationship.
    if resolved == q:
        linked = follow_plan(req, groups, rows)
        if linked and linked.rows and not has(CAUSE, q):
            return linked.output()
        complete = complete_event(req, groups, rows, None)
        if (
            complete
            and complete.outcome == "partial"
            and complete.limit == ""
            and has(r"\b(exact|precise|duration|fixed|specific)\b", q)
        ):
            return complete.output()
    if resolved == q and resolved.count("?") <= 1:
        for result in (grouped(req, rows), paired_events(req, groups)):
            if (
                result
                and result.rows
                and result.outcome in ("supported", "comparison", "partial")
                and not has(CAUSE, q)
            ):
                return result.output()
        if req.compare and not has(
            r"\b(?:duration|clock|morning|as long|cause|why)\b", q
        ):
            result = compare_table(req, [s for s in rows if not s.is_heading])
            if result and result.rows and result.outcome == "comparison":
                return result.output()
    usable = [
        h
        for h in ranked
        if h.matches
        and (
            not dates
            or month(h.event.first) in dates
            or h.event.first.kind == "leaflet"
            and has("leaflet", resolved)
        )
    ]
    if has(r"\b(?:my history|i wrote|i write|my notes?)\b", resolved):
        usable = [h for h in usable if h.event.first.note]
        if not usable and not keys(resolved):
            usable = [h for h in ranked if h.event.first.note]
    # A verb that occurs in advice does not establish a past action.
    # Particularly important for weak, single-word retrieval matches.
    if has(r"\b(?:did i|was i|were we|have i)\b", q) and not has(
        r"\b(?:advi\w*|should|told|asked|recommend\w*|instruct\w*|plan|leaflet|given|prescribed|supposed|allowed|need\w*)\b",
        q,
    ):
        usable = [
            h for h in usable if not (len(h.matches) < 2 and instruction(h.event))
        ]
    if not usable:
        if not dates and has(r"\b(?:myself|did i|was i|i have|my own)\b", q):
            return reply(
                [
                    (
                        "I couldn’t verify that detail about you in the available entries. Which visit should I check?",
                        [],
                    )
                ],
                condition="unknown",
            )
        if len(dates) == 1 and ranked and any(h.matches for h in ranked):
            return reply(
                [
                    (
                        f"I couldn’t verify that detail for {calendar.month_name[dates[0]]}. Would a different visit help?",
                        [],
                    )
                ],
                condition="unknown",
            )
        if not dates and has(r"\b(history|write|wrote)\b", q) and not keys(q):
            notes = [g for g in pool if g.first.note]
            if len(notes) == 1:
                return reply([(attributed(notes[0], notes[0].text), notes[0].rows)])
        return uncertain(q)
    if has(r"\b(left|right)\b", resolved) and not has(
        r"\b(right now|left before|left after)\b", resolved
    ):
        side_hits = [h for h in usable if has(r"\b(left|right)\b", h.event.text)]
        if side_hits:
            usable = side_hits
    best = usable[0]
    g = best.event
    # Do not substitute a different subject sharing only generic words.
    # Preserve proper names. A near match to a different named entity is unsafe.
    names = {
        w.lower()
        for w in re.findall(r"(?<!^)(?<= )[A-Z][a-z]{2,}", resolved)
        if w.lower() not in calendar.month_name
        and w not in calendar.month_name
        and w.lower()
        not in (
            "what",
            "when",
            "which",
            "who",
            "how",
            "why",
            "where",
            "did",
            "may",
            "was",
            "the",
            "my",
            "can",
            "and",
            "so",
            "before",
        )
    }
    if (
        names
        and not any(
            names & set(re.findall("[a-z]+", body(x.event).lower())) for x in usable
        )
        and len(best.matches) < 3
    ):
        return uncertain(q)
    follow = resolved != q
    if follow and has(QUANTITY, q):
        numeric = [
            h
            for h in usable
            if re.search(r"\d", h.event.text)
            and len(h.matches) >= 2
            and not h.event.first.columns
            and len(h.event.first.cells) == 2
        ]
        if numeric:
            g = (
                min(numeric, key=lambda h: h.event.first.date or "").event
                if has(r"\bfirst\b", resolved)
                else numeric[0].event
            )
            return reply(
                [(f"{g.first.title} ({g.first.date}) recorded {g.text}.", g.rows)]
            )
    peers = [
        h.event
        for h in usable
        if h.matches == best.matches
        and h.event.first.doc != g.first.doc
        and h.event.first.kind == g.first.kind
        and abs(h.score - best.score) < 0.9
    ]
    if peers and not dates and not has(r"\b(both|all|compare|changes?|each)\b", q):
        values = sorted([g, *peers], key=lambda v: v.first.date or "")
        if has(r"\b(first|earliest)\b", q):
            g = values[0]
        elif has(r"\b(latest|last|recent)\b", q):
            g = values[-1]
        elif follow and has(r"\b(other|earlier|before)\b", q):
            prev = months(history[-1])
            candidates = [v for v in values if month(v.first) not in prev]
            if len(candidates) != 1:
                return uncertain(q, True)
            g = candidates[0]
        elif (
            len(values) == 2
            and values[0].first.date == values[1].first.date
            and values[0].text != values[1].text
            and len(keys(values[0].text) & keys(values[1].text)) >= 1
        ):
            return reply(
                [
                    (
                        f"{v.first.title} ({v.first.date}) says “{body(v)}”",
                        support(v, rows),
                    )
                    for v in values
                ],
                "I can’t resolve this difference from these entries. Ask your clinician which applies.",
                "conflict",
            )
        elif (
            len({month(v.first) for v in values}) > 1
            and len(best.matches) >= 1
            and all(month(v.first) for v in values)
        ):
            options = list(
                dict.fromkeys(calendar.month_name[month(v.first)] for v in values)
            )
            return reply(
                [("Which record do you mean?", [])],
                condition="clarify",
                choices=options[:4],
            )
    # Preserve a shared fact across an explicitly requested sequence of visits.
    selected = [g]
    if len(dates) > 1:
        selected = []
        for d in dates:
            h = next(
                (
                    x
                    for x in usable
                    if month(x.event.first) == d and x.event.first.kind != "leaflet"
                ),
                None,
            )
            if h:
                selected.append(h.event)
    causal = has(CAUSE, q)
    if causal:
        personal = next(
            (
                h.event
                for h in usable
                if h.event.first.kind != "leaflet" and not h.event.first.note
            ),
            None,
        )
        general = next(
            (h.event for h in usable if h.event.first.kind == "leaflet"), None
        )
        if personal:
            selected = [personal]
        if general and has("leaflet|guidance", q):
            selected.append(general)
    # Earlier events can have a different level of detail than current measurements.
    if (
        has(PRIOR, resolved)
        and has(r"\b(where|previous|earlier|before)\b", resolved)
        and not follow
    ):
        earlier = [
            h
            for h in usable
            if has(PRIOR, h.event.text)
            and len(h.matches) >= 2
            and not h.event.first.columns
        ]
        if earlier:
            selected = [earlier[0].event]
    # Expand a plan through a unique later typed observation.
    if has(r"\b(result|results|outcome|reading)\b", q) and has(
        r"\b(ask\w*|request\w*|order\w*|plan\w*)\b", g.text
    ):
        later = [
            x
            for x in pool
            if x.first.columns
            and x.first.date
            and g.first.date
            and x.first.date > g.first.date
            and keys(label(x.first)) & keys(g.text)
        ]
        if len(later) == 1:
            selected.append(later[0])
    if not selected:
        return uncertain(q)
    if len(selected) == 1 and len(dates) <= 1 and not causal and not follow:
        # Resolve independently named parts rather than treating a multi-part question as one span.
        for fragment in re.split(
            r"\?\s+|\band (?=who|what|where|how|when|why)", q, flags=re.I
        )[1:3]:
            extra = keys(fragment) - keys(body(selected[0]))
            if not extra:
                continue
            supplement = next(
                (
                    h.event
                    for h in rank(fragment, [item.event for item in usable])
                    if h.matches
                    and h.event not in selected
                    and (
                        extra & h.matches
                        or not (keys(fragment) & keys(body(selected[0])))
                    )
                ),
                None,
            )
            if supplement:
                selected.append(supplement)
    if any(x.first.columns and not render_row(x.first) for x in selected):
        return uncertain(q, True)
    failure = ""
    drafts = []
    # Put the selected bundles in scope even when another section ranked higher.

    evidence = [Hit(x, 0, frozenset()) for x in selected]
    evidence.extend(
        h
        for h in hits
        if h.event not in selected
        and h in usable
        and not (len(selected) == 1 and list(forms(selected[0])))
        and (len(h.matches) >= len(best.matches) or len(selected) > 1)
    )
    # A lone lexical overlap cannot establish an otherwise unmatched field.
    # Retain strong context (follow-ups, scoped observations and instructions).
    if (
        not follow
        and not has(QUANTITY, q)
        and q.count("?") <= 1
        and selected[0].first.kind == "document"
        and not dates
        and len(selected) == 1
        and not causal
        and len(best.matches) == 1
        and len(need(req).focus - answers.GENERIC) >= 3
        and not list(forms(selected[0]))
        and not instruction(selected[0])
        and not selected[0].first.columns
        and not selected[0].first.note
        and len(keys(resolved) - keys(body(selected[0]))) >= 2
        and not keys(resolved) & keys(selected[0].first.section)
    ):
        return uncertain(q)
    missing_price = has(PRICE, q) and not has(
        PRICE + r"|[$£€]", " ".join(body(x) for x in selected)
    )
    if missing_price:
        return reply(
            [("I couldn’t verify a price for that item.", [])], condition="unknown"
        )
    if not getattr(selector, "verify_only", False) and not all(
        x.first.columns or instruction(x) or duration(q, x) for x in selected
    ):
        try:
            drafts = generate(selector, q, resolved, evidence, pool)
        except ModelError as exc:
            failure = str(exc)
    mode = (
        "verified"
        if all(x.first.columns or instruction(x) for x in selected)
        else ("fallback" if failure or not drafts else "selection")
    )
    # A validated choice can disambiguate two similarly ranked events.
    if (
        len(selected) == 1
        and selected[0] == best.event
        and not causal
        and not follow
        and not dates
    ):
        eligible = [
            h.event
            for h in usable
            if h.matches >= best.matches
            and h.score >= best.score * 0.85
            and h.event.first.kind == g.first.kind
        ]
        choice = next((v for _, v in drafts if v in eligible), None)
        if choice:
            selected = [choice]
    parts = []
    gap = ""
    joined = (
        len(drafts) == 2
        and drafts[0][0] == drafts[1][0]
        and joined_claim(drafts[0][0], selected)
    )
    if joined:
        parts.append(
            (drafts[0][0], [source for v in selected for source in support(v, rows)])
        )
        mode = "generated"
    for v in [] if joined else selected:
        s = v.first
        text = body(v)
        rewrite = next((t for t, x in drafts if x == v), None)
        # A copied fragment must not bypass the same presentation layer
        # used when inference is unavailable.
        if rewrite and (canonical(rewrite) == canonical(text) or rewrite in forms(v)):
            rewrite = None
            if mode != "generated":
                mode = "selection"
        if rewrite:
            mode = "generated" if rewrite != text else "selection"
            text = rewrite
        elif (
            not s.columns
            and not instruction(v)
            and mode not in ("generated", "selection")
        ):
            mode = "fallback"
        if comparison := duration(q, v):
            text = comparison
            mode = "verified"
        elif not s.note and s.kind != "leaflet":
            text = present(v, text)
            if rewrite and instruction(v):
                mode = "verified"
        if (
            len(selected) > 1
            and s.date
            and s.kind != "leaflet"
            and str(s.date[:4]) not in text
        ):
            text = calendar.month_name[month(s)] + " — " + text
        parts.append((attributed(v, text), support(v, rows)))
    combined = " ".join(body(x) for x in selected)
    if causal and not any(
        has(r"\b(?:due to|caused by|attributed to|because of|result of)\b", body(x))
        for x in selected
        if x.first.kind != "leaflet"
    ):
        gap = "I couldn’t verify that cause in the personal record."
    elif has(r"\b(?:numbers?|readings?|figures?|values?)\b", q) and not re.search(
        r"\d", combined
    ):
        gap = "That entry doesn’t give the figures for this event."
    elif (
        has(QUANTITY, q)
        and not has(PRICE, q)
        and not re.search(
            r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b",
            combined,
            re.I,
        )
    ):
        gap = "I couldn’t verify the numbers for that particular event."
    elif len(dates) > 1 and len(selected) < len(dates):
        gap = "I couldn’t verify the other visit."
    elif all(x.first.kind == "leaflet" for x in selected) and not has(
        "leaflet|general", q
    ):
        gap = "This is general information. It doesn’t tell me whether that happened to you."
    else:
        for piece in re.split(
            r"\?\s+|\band (?=who|what|where|how|when|why)", q, flags=re.I
        )[1:]:
            if keys(piece) and not keys(piece) & keys(combined):
                gap = (
                    "I couldn’t verify the part you asked about here — “"
                    + piece.strip()
                    + "”"
                )
                break
    # In a confirmation turn, the old topic is context, not evidence
    # that the user's newly proposed alternative is true.
    confirmation = follow and has(r"^(?:was|is|could|did|does) (?:it|that|this)\b", q)
    if confirmation and not gap:
        proposed = keys(q) - keys(" ".join(history[-2:]))
        if proposed and not proposed & keys(combined):
            gap = "I couldn’t confirm that from this entry."
    if gap and (causal or confirmation):
        parts.insert(0, (gap, []))
    elif gap:
        parts.append((gap, []))
    if failure:
        gap += (
            " The local reader "
            + ("timed out" if failure == "timeout" else "couldn’t finish")
            + " and you can retry."
        )
    if (
        mode == "fallback"
        and not gap
        and len(keys(q) - keys(combined)) >= 3
        and len(best.matches) < 2
    ):
        gap = "I found this detail, but I’m unsure whether it answers your question. Which part should I check next?"
    result = reply(parts, gap, mode=mode)
    if gap and gap in result["lead"]:
        result["uncertainty"] = ""
    if failure:
        result["error"] = failure
    return result


def overview(q, resolved, ranked, selector, pool):
    """Compose a scoped narrative when several independent observations match."""
    if (
        not ranked
        or has(answers.EXACT, q)
        or has(CAUSE, q)
        or has(QUANTITY, q)
        or has(r"\b(?:difference|higher|lower|more|less)\b", q)
        or not has(
            r"\b(?:describe|summari[sz]e|overview|everything|throughout|explain|tell me about|walk me through|full picture|what else)\b",
            q,
        )
    ):
        return
    dates = months(resolved)
    scope = keys(resolved) - keys(
        "describe summarize summarise overview everything throughout explain full picture walk through recorded record notes document information"
    )
    if not scope:
        return
    chosen = []
    for hit in ranked:
        event = hit.event
        if (
            not scope & hit.matches
            or instruction(event)
            or not list(forms(event))
            or len(event.rows) != 1
            or dates
            and month(event.first) not in dates
            or not applicable(resolved, event.first.section, event.text)
        ):
            continue
        if chosen and not any(scope & hit.matches & other.matches for other in chosen):
            continue
        if any(
            other.event.text == event.text
            and other.event.first.date == event.first.date
            for other in chosen
        ):
            continue
        chosen.append(hit)
    if not 2 <= len(chosen) <= 4 or set(dates) - {month(h.event.first) for h in chosen}:
        return
    chosen.sort(key=lambda h: (h.event.first.date, h.event.first.start))
    # Leave incompatible or potentially conflicting statements to the
    # conflict handler. A model must not choose between them.
    if len({(h.event.first.date, h.event.first.doc) for h in chosen}) != len(
        {h.event.first.date for h in chosen}
    ):
        return
    if any(has(r"\b(no|not|never|denies|without)\b", h.event.text) for h in chosen):
        return
    try:
        drafts = (
            []
            if getattr(selector, "verify_only", False)
            else generate(selector, q, resolved, chosen, pool)
        )
    except ModelError:
        drafts = []
    events = [h.event for h in chosen]
    parts = []
    authored = 0
    for event in events:
        text = next(
            (t for t, g in drafts if g == event and dated_predicate(t, event)), None
        )
        if text and text not in forms(event):
            authored += 1
        else:
            text = next(forms(event))
        parts.append((text, event.rows))
    mode = (
        "generated"
        if authored == len(parts)
        else "partial_generation"
        if authored
        else "fallback"
    )
    return reply(parts, mode=mode)


def passage_context(result, q, ref):
    """Keep extra conditions from the cited passage beside a short field answer."""
    if (
        ref["kind"] != "document"
        or not ref["date"]
        or ref["cells"]
        or ref["topic"] is None
        or len(result["lead"].split()) > 32
    ):
        return
    text = ref["excerpt"].strip()
    if (
        not text
        or len(text) > 300
        or blocked(text)
        or not applicable(q, ref["section"], text)
        or has(
            r"(?i)\b(?:name|address|patient|email|phone|dob|identifier|id)\s*:|https?://|@|[<>]",
            text,
        )
        or not keys(text) & keys(result["lead"] + " " + q)
    ):
        return
    if canonical(text) in canonical(result["lead"]):
        return
    # Do not synthesize additional clinical claims or convert instructions
    # to observations. Quote the complete anchor including its qualifications.
    result["details"] = [
        dict(
            text=f"The full entry reads “{text}”",
            source=ref["id"],
        )
    ]


def explain(result, q, resolved, selector, pool, turns):
    """Keep typed decisions intact. Narrate only the exact observation they cite."""
    if (
        result["outcome"] != "supported"
        or result.get("error")
        or result.get("details")
        or result.get("uncertainty")
        or len(result["sources"]) != 1
        or len(result["lead_sources"]) != 1
        or has(answers.EXACT, q)
    ):
        return
    ref = result["sources"][0]
    if result["lead_sources"] != [ref["id"]]:
        return
    if ref["topic"] is not None:
        passage_context(result, resolved, ref)
        return
    if has(CAUSE, q):
        return
    row = next((s for g in pool for s in g.rows if s.id == ref["id"]), None)
    if not row or row.kind != "document" or not row.date or row.cells or row.columns:
        return
    event = Event((row,))
    if not applicable(resolved, row.section, row.excerpt):
        return
    if instruction(event):
        result["lead"] = result["explanation"] = present(event, event.text)
        result["parts"] = [dict(text=result["lead"], links=[row.id])]
        result["details"] = [
            dict(
                text="This is an instruction in the record. It doesn’t establish whether you followed it or whether it still applies today.",
                source=row.id,
            )
        ]
        return
    if not list(forms(event)):
        # Open prose can be quoted with attribution even if its subject
        # cannot safely be converted to second person.
        if (
            row.section
            and len(row.section) < 65
            and not blocked(row.section)
            and len(result["lead"]) < 160
            and result.get("mode") == "fallback"
        ):
            day = date.fromisoformat(row.date)
            result["details"] = [
                dict(
                    text=f"This comes from “{row.section}” in {row.title}, dated {day.day} {day:%B %Y}.",
                    source=row.id,
                )
            ]
        return
    mode = result.get("mode", "verified")
    if mode == "verified" and hasattr(selector, "completion"):
        try:
            drafts = generate(selector, q, resolved, [Hit(event, 0, frozenset())], pool)
        except ModelError:
            drafts = []
        result["mode"] = "fallback"
        for sentence, target in drafts:
            if target != event or canonical(sentence) == canonical(event.text):
                continue
            if sentence in forms(event):
                result["mode"] = "selection"
                continue
            result["lead"] = result["explanation"] = sentence
            result["parts"] = [dict(text=sentence, links=[row.id])]
            result["mode"] = "generated"
            break
    # A date follow-up can be read alongside the last observation. Recheck
    # both entries against the current corpus and never trust client prose.
    if resolved != q and turns and len(turns[-1]) == 1 and months(q):
        prior = turns[-1][0]
        source = prior.first
        if (
            source.date
            and source.date != row.date
            and len(prior.rows) == 1
            and source.section == row.section
            and source.id != row.id
            and applicable(resolved, source.section, source.excerpt)
            and not instruction(prior)
            and list(forms(prior))
            and keys(body(prior)) & keys(body(event)) & keys(resolved)
            and prior.text.split()[0].casefold() == event.text.split()[0].casefold()
        ):
            result["sources"].append(asdict(source))
            result["claims"].append(dict(source=source.id, quote=source.excerpt))
            result["details"] = [dict(text=next(forms(prior)), source=source.id)]
            return
    # Clarify what a single observation can establish without guessing
    # the person's current status or interpreting a symptom as a diagnosis.
    day = date.fromisoformat(row.date)
    origin = f"Your {row.title} dated {day.day} {day:%B %Y} records this under “{row.section.title()}”."
    if has(r"\b(?:after|before)\b", event.text):
        context = (
            "The timing is documented, but this entry alone can’t establish a cause."
        )
    elif has(
        r"\b(?:daily|weekly|monthly|per (?:day|week|month)|a (?:day|week|month))\b",
        event.text,
    ):
        context = "That frequency describes your routine at the time of the note. It may have changed since then."
    elif has(r"\b(?:now|today|current\w*|still|usually)\b", q):
        context = "This is a dated observation. It doesn’t confirm whether the same is true today."
    elif has(r"\b(?:no|not|denies)\b", event.text):
        context = "The entry describes that point in time. It doesn’t rule out a different experience before or since."
    else:
        context = ""
    result["details"] = [dict(text=(origin + " " + context).strip(), source=row.id)]


def respond(data, selector, path):
    q = data.question
    thread_data = data
    factual = split_request(q)
    # Check the current request first. Check combined intent only after
    # resolving the active topic so an unrelated prior decision cannot leak.
    if blocked(q):
        return uncertain(q)
    if answers.requires_decision(interpret(factual or q)):
        return answers.decision()
    try:
        with connection(path) as db:
            stamp = epoch(db)
            rows = list(page_sources(db))
            refs = list(answers.sources(db))
            if (
                sum(bool(s.doc) for s in refs)
                != db.execute("select count(*) from passages").fetchone()[0]
            ):
                raise answers.Changed()
            pool, groups = corpus(db, rows, [s for s in refs if s.note])
        from .identity import identity
        from .library import continuation, read_library
        from .thread import focus

        personal = (
            identity(q, rows, reply) if not factual and not source_request(q) else None
        )
        if source_request(q) and data.history and data.prior_sources:
            # Recompute the previous field from the live collection. A stale
            # or invented source ID must never authorize a header lookup.
            previous = identity(data.history[-1], rows, reply)
            if (
                previous
                and previous["lead_sources"]
                and set(previous["lead_sources"]) == set(data.prior_sources[-1])
            ):
                personal = previous
        if (
            not personal
            and not factual
            and not data.history
            and hasattr(selector, "vectors")
        ):
            from .labelled import allergies, encounters, labelled

            personal = (
                allergies(q, rows, reply)
                or encounters(q, rows, reply)
                or labelled(q, rows, reply)
            )
        if personal:
            return finalize(personal, path, stamp, q, factual)
        data, ambiguous = focus(data, pool, selector)
        if ambiguous and not factual:
            return uncertain(q, ambiguous=True)
        resolved = q if source_request(q) else resolve(factual or q, data.history)
        if blocked(resolved):
            return uncertain(q)
        if answers.requires_decision(interpret(resolved)):
            return answers.decision()

        conversational = (
            getattr(data, "whole_library", False) or hasattr(selector, "vectors")
        ) and hasattr(selector, "completion")
        scope = ""
        from .relations import relate

        relation = None
        candidate = None
        if conversational and not factual and not has(answers.EXACT, q):
            # Arithmetic, decisions and source navigation must keep their
            # verified results regardless of what the model proposes.
            turns = live_turns(data.history, data.prior_sources, pool)
            trace = recall(q, turns, rows, reply)
            if not trace:
                from .conversation import linked_difference
                from .panels import panel_answer

                relation = (
                    panel_answer(q, turns, rows, reply)
                    or linked_difference(q, turns, reply, selector)
                    or relate(data, selector, turns, pool, rows, reply)
                )
            if (
                not trace
                and not relation
                and getattr(selector, "vectors", None) is not None
                and hasattr(selector, "model")
                and not data.whole_library
            ):
                from .dialogue import compose_answer
                from .episodes import pack, preparation

                context = (
                    live_turns(thread_data.history, thread_data.prior_sources, pool)
                    if preparation(q)
                    or has(
                        r"\b(?:earlier|later|former|latter|same|these|those) (?:two )?(?:notes?|reports?|visits?|appointments?|consultations?)\b",
                        q,
                    )
                    else turns
                )
                from .context_plan import PartialSelection
                from .context_plan import plan as contextualize
                from .reading import review, scope_checked

                items = review(data, selector, pool, context, applicable)
                if items is None:
                    seed = pack(data, selector, pool, context)
                    items = contextualize(
                        data, selector, pool, context, seed, applicable
                    )
                items = scope_checked(q, items)
                if items is None:
                    relation = reply(
                        [
                            (
                                "I couldn’t verify that detail in the entry we were discussing. That doesn’t tell us whether it happened.",
                                [],
                            )
                        ],
                        condition="unknown",
                    )
                elif isinstance(items, PartialSelection) and not items.items:
                    relation = uncertain(q)
                elif isinstance(items, PartialSelection):
                    relation = compose_answer(
                        data, selector, items.items, reply, missing_detail=items.gap
                    )
                elif items:
                    relation = compose_answer(data, selector, items, reply)
            if not trace and not relation:
                from .sections import locate

                relation = locate(data, selector, turns, rows, reply, applicable)
            if relation:
                scope = (
                    "episode"
                    if any("origin" in p for p in relation.get("parts", []))
                    else "relations"
                )
            elif not trace and not has(
                r"\b(difference|higher|lower|more|less|fewer|longer|shorter|calculate)\b",
                q,
            ):
                candidate, scope = read_library(
                    data, selector, resolved, pool, rows, reply, applicable
                )
        # Validate scope against the existing record solver. A draft may
        # not hide a conflicting result, an unknown or a missing field.
        if candidate:

            class VerificationOnly:
                verify_only = True

            checked = plan(
                q,
                resolved,
                data.history,
                VerificationOnly(),
                pool,
                groups,
                rows,
                path,
                data.prior_sources,
            )
            from_semantic = candidate.pop("_semantic_match", False)
            req = interpret(q)
            rescue = (
                from_semantic
                and checked["outcome"] == "unknown"
                and not checked["sources"]
                and not data.history
                and not has(CAUSE, q)
                and not has(QUANTITY, q)
                and not has(
                    r"\b(?:now|current\w*|still|compare|difference|change\w*|before|after|only|never|without|not|no|why|and|or)\b",
                    q,
                )
                and not req.attributes
                and not req.compare
                and not req.ambiguous
                and not req.appointment
                and not req.personal
                and not has(PRICE, q)
                and not has(
                    r"\b(?:diagnos\w*|should|advi\w*|dose|prescri\w*|allerg\w*|medic\w*|treatment|safe|risk|goal|target)\b",
                    q,
                )
                and not re.search(r"\d", q)
            )
            if rescue or (
                checked["outcome"] == "supported"
                and not checked["details"]
                and set(checked["lead_sources"]) == set(candidate["lead_sources"])
                and not checked.get("uncertainty")
            ):
                result = candidate
                if rescue:
                    result["uncertainty"] = (
                        "This entry appears related to your question. Please check the wording in the source."
                    )
                    result["heading"] = "A related entry"
                    result["partial"] = True
                    result["state"] = "unclear"
                    result["outcome"] = result["condition"] = "partial"
                    if from_semantic == "related":
                        result["uncertainty"] = (
                            "This is the closest entry I found. I can’t confirm it describes exactly what you meant. "
                            "Is this the event you were asking about?"
                        )
            else:
                candidate = None
        more = None
        if conversational and scope and not factual and not relation:
            more = continuation(data, pool, rows, reply, applicable)
        if relation:
            result = relation
        elif more and (
            candidate is None
            or set(candidate["lead_sources"]) <= set(data.prior_sources[-1])
        ):
            result = more
        elif candidate is None:
            result = plan(
                factual or q,
                resolved,
                data.history,
                selector,
                pool,
                groups,
                rows,
                path,
                data.prior_sources,
            )
        result["context_scope"] = scope
        result["context_tokens"] = getattr(selector, "context_tokens", 0)
        if not result.pop("_recall", False) and not factual and scope != "episode":
            explain(
                result,
                q,
                resolved,
                selector,
                pool,
                live_turns(data.history, data.prior_sources, pool),
            )
        return finalize(result, path, stamp, q, factual)
    except InvalidPage:
        raise answers.Changed() from None


def finalize(result, path, stamp, q, factual):
    try:
        with connection(path) as db:
            live = {s.id: asdict(s) for s in live_sources(db)}
            if stamp != epoch(db) or any(
                live.get(s["id"]) != s for s in result["sources"]
            ):
                raise answers.Changed()
    except InvalidPage:
        raise answers.Changed() from None
    if factual:
        result.update(
            outcome="mixed",
            condition="mixed",
            lead=result["lead"] + " Your doctor needs to make the treatment decision.",
        )
    if result["outcome"] in ("partial", "unknown", "mixed") and not result.get(
        "suggested_question"
    ):
        result["suggested_question"] = q
    result["request_id"] = uuid.uuid4().hex
    return result
