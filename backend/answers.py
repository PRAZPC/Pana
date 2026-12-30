import re
import time
import unicodedata
from dataclasses import asdict
from datetime import date

from .db import connection, epoch
from .direct import (
    Brief,
    compose,
    missing,
    recorded_list,
    short,
    split_request,
    strip_lookup,
)
from .evidence import followup, has, linked, sources, trend
from .model import Alternatives, ModelError
from .retrieval import (
    blocked,
    expand,
    interval_evidence,
    rank,
    semantic_candidates,
    tokens,
)
from .sufficiency import State, fact, interpret, scoped_candidates, verify


class Changed(Exception):
    pass


TEMPLATES = {
    "review": "Could we check these records together?",
    "explain": "Could you explain what changed and what it means for me?",
    "plan": "Could we go over my plan for the next visit?",
}


def response(
    state,
    heading,
    unclear="",
    suggestion=TEMPLATES["review"],
    rows=(),
    error=None,
    explanation="",
):
    return dict(
        state=state,
        topic=heading,
        lead=unclear
        if state in ("ask_doctor", "unavailable")
        else explanation or heading,
        outcome={
            "ask_doctor": "decision",
            "unavailable": "error",
            "unclear": "unknown",
            "compare": "comparison",
        }.get(state, "supported"),
        lead_sources=[s.id for s in rows],
        heading=heading,
        explanation=explanation,
        guide=None,
        uncertainty=unclear,
        suggested_question=suggestion,
        claims=[{"source": s.id, "quote": s.excerpt} for s in rows],
        sources=[asdict(s) for s in rows],
        trend=trend(rows),
        error=error,
    )


def decision():
    return response(
        "ask_doctor",
        "Your doctor can help you decide",
        "Please ask your doctor to decide what treatment or dose is right for you. I can only check recorded instructions.",
        "Could you confirm what I should do and why?",
    )


def unknown():
    return response(
        "unclear",
        "I couldn’t find that information in your records.",
        "Try asking about one medicine, test or visit by name. Something may have happened even if it isn’t written here.",
        "Could you help me fill in this gap in my records?",
    )


def day_label(value):
    day = date.fromisoformat(value)
    return f"{day.day} {day.strftime('%B %Y')}"


def render(q, selected, missing, template, intent=None):
    heading = "What your records say"
    suggestion = TEMPLATES[template]
    uncertain = "Your doctor can help explain what these entries mean for you."
    docs = [s for s in selected if s.doc]
    explanation = ""
    terms = tokens(q)
    plan = followup(docs) if "follow" in terms else None
    comparison = has(
        r"before and after|earlier and later|then and now|chang|differ|compar|versus|\bvs\b|disagree|trend|over time|between|improv|worse|better|conflict|from .+ to |progress|side by side|\b(?:at both|(?:in |at )?each (?:place|visit|appointment|clinic|hospital|date))\b",
        q,
    )
    state = (
        "compare"
        if (
            comparison
            or intent == "compare"
            and has("sequence|across|since|through|earliest|latest|amounts|readings", q)
        )
        and len({s.date for s in docs}) > 1
        else "supported"
    )
    # A chart is itself a comparison, even without an explicit comparison verb.
    if trend(docs):
        state = "compare"
    reported = [s for s in docs if "Reported at hospital" in s.label]
    if not docs:
        heading = "From your own notes"
        uncertain = (
            "These are your own words. They may differ from what a doctor recorded."
        )
    elif docs[0].kind == "leaflet":
        heading = "General information from the leaflet"
        uncertain = "The leaflet gives general information. It can’t tell you your own result or what treatment you need."
    elif reported:
        heading = "The hospital recorded what it was told"
        explanation = "The hospital wrote down a list it was given. It wasn’t checked against the records."
        if any(linked(s) and s.date > reported[-1].date for s in docs):
            explanation += " The later clinic note refers back to an earlier plan."
        uncertain = "The list alone can’t show what you took or which medicines to take now. Ask your doctor to check the plan."
        suggestion = (
            "Could we check my medicine strips against the plan you want me to follow?"
        )
        for word in sorted(tokens(q)):
            if not word.isalpha():
                continue
            if len(word) < 4 or word in {
                "clinic",
                "hospital",
                "medicine",
                "regular",
                "dose",
                "tablets",
                "tablet",
                "prescribed",
                "patient",
                "reported",
                "taking",
                "take",
            }:
                continue

            def amount(s, word=word):
                return re.search(
                    r"\b"
                    + re.escape(word)
                    + r"\b[^\d.;]{0,25}(\d+(?:\.\d+)?)\s*mg\b(?!/)",
                    s.excerpt,
                    re.I,
                )

            if any(
                amount(r) and amount(c) and amount(r)[1] != amount(c)[1]
                for r in reported
                for c in docs
                if c.label == "Clinic plan" and c.date < r.date
            ):
                heading = "The clinic and hospital list different amounts"
                uncertain = "I can’t tell why the amounts differ. " + uncertain
                break
    elif (
        "cholesterol" in terms
        and "medicine" not in terms
        and all(
            has(r"\b(?:cholesterol|ldl|hdl)\b", s.excerpt)
            and (s.context or has(r"mg/|mmol/", s.excerpt))
            for s in docs
        )
    ):
        heading = "Your recorded cholesterol results"
        uncertain = "A lab range may differ from your own goal. Ask your doctor what these results mean for you."
    elif "family" in tokens(q):
        heading = "What was recorded about your family"
        uncertain = "A condition in your family doesn’t mean you have it too."
    elif "vaccine" in terms:
        heading = "Vaccinations and discussions"
        confirmed = [s for s in docs if s.label.endswith("· given")]
        qualified = [
            s
            for s in docs
            if has(
                r"\b(?:not|never|no|declined|deferred)\b.{0,18}(?:given|administered|received|vaccin)|discuss",
                s.excerpt,
            )
        ]
        if qualified and confirmed and len({s.date for s in docs}) > 1:
            state = "compare"
            heading = "What was given and what was discussed"
        elif has(
            r"\b(did i|have i|was i|got|given|received|had|already|done|administered|get)\b",
            q,
        ) and (qualified or not confirmed):
            state = "unclear"
            heading = "I couldn’t confirm that from a discussion alone"
        uncertain = "A discussion or a due date doesn’t tell us that a shot was given."
        if confirmed and qualified:
            explanation = "The entries describe different events. Check the name of the vaccine beside each one."
    elif "eye" in tokens(q) or "screen" in tokens(q):
        heading = "What the screening record says"
        uncertain = "A suggestion for when to return doesn’t mean an appointment has been booked."
    elif trend(selected):
        heading = "Your recorded HbA1c results"
        uncertain = "A range printed on a lab report may differ from your own goal. Ask your doctor what the change means for you."
    elif plan:
        heading = "Your next visit"
        explanation = f"The clinic note lists {day_label(plan[0])} for follow-up."
        suggestion = TEMPLATES["plan"]
        uncertain = "The clinic can confirm the arrangements."
    elif "medicine" in terms or any(fact(s).names & terms for s in docs):
        heading = "What was written about your medicines"
        if any(s.label.endswith("limited course") for s in docs):
            explanation = "The hospital entry mentions a short course. Check the number of days in the original wording."
        elif any(has(r"\bstopped\b", s.excerpt) for s in docs):
            explanation = "One entry mentions stopping a medicine. Check the name and date in that entry."
        uncertain = "An older prescription can’t tell you what to take now. A medicine missing from a later list may still be part of your plan."
    elif state == "compare":
        heading = "Your records, from earliest to latest"
    if missing:
        explanation = ""
        state = "unclear"
        uncertain = "I couldn’t verify the earlier plan mentioned here. I can’t fill in its details."
    if (
        has(r"\b(time|hour|o.clock)\b", q)
        and not has(r"over time|how many times", q)
        and "follow" in tokens(q)
        and not any(has(r"\d:\d\d|\d\s*(am|pm)\b", s.excerpt) for s in docs)
    ):
        state = "unclear"
        heading = "I couldn’t verify an appointment time"
        uncertain = "The date alone doesn’t tell us the time. Please confirm it with the clinic."
    if has(r"\b(goal|target)\b", q) and not any(
        has(r"(personal|your|her|individual).{0,15}(target|goal)", s.excerpt)
        for s in docs
    ):
        state = "unclear"
        explanation = ""
        heading = "I couldn’t confirm a personal target"
        uncertain = "A range on a lab report doesn’t tell you which result to aim for. Ask your doctor about your own goal."
    if docs and any(s.note for s in selected):
        uncertain += " Your notes are separate from the records."
    return response(
        state, heading, uncertain, suggestion, selected, explanation=explanation
    )


def preview(q, s):
    # Only the selector gets a preview. Quotes always come from the complete span.
    text = s.excerpt
    if len(text) > 108:
        marks = list(
            re.finditer(
                r"\b(?:not|never|unchecked|unverified|stopped|except|limited|discussed|previous)\b",
                text,
                re.I,
            )
        )
        query = tokens(q)
        hits = [m for m in re.finditer(r"\b\w+\b", text) if m[0].lower() in query]
        match = next(iter(marks or hits), None)
        start = max(0, min(len(text) - 108, match.start() - 42)) if match else 0
        text = (
            ("…" if start else "")
            + text[start : start + 108]
            + ("…" if start + 108 < len(text) else "")
        )
    return " ".join(filter(None, [s.date, s.label, text]))


def _lookup(req, rows, model, baseline, reconcile, profile):
    q = req.question
    tick = time.perf_counter()

    def stage(name):
        nonlocal tick
        t = time.perf_counter()
        if profile is not None:
            profile[name + "_ms"] = (t - tick) * 1000
        tick = t

    picks, eligible = scoped_candidates(req, *rank(q, rows))
    stage("rank")
    if not picks:
        return unknown()
    if not eligible and not baseline:
        # Secondary vocabulary bridges require model selection and the same live validation.
        picks = eligible = semantic_candidates(q, rows)
        if not picks:
            return unknown()
    if baseline:
        chosen = picks[:3] if eligible else []
        template = "review"
    else:
        candidates = {str(i): s for i, s in enumerate(picks)}
        try:
            items = {key: preview(q, s) for key, s in candidates.items()}
            stage("prepare")
            result = model.select(q, items)
            stage("selector")
            if profile is not None:
                profile.update(getattr(getattr(model, "metrics", None), "last", {}))
            if set(result.ids) - candidates.keys():
                raise ModelError("invalid")
        except ModelError as e:
            reasons = {
                "busy": "Another check is still running. Try again in a moment.",
                "timeout": "This check took too long. Try a shorter question.",
                "context": "Try asking about one thing at a time.",
                "invalid": "I couldn’t verify the answer. Try asking in a different way.",
            }
            return response(
                "unavailable",
                "I couldn’t finish checking",
                reasons.get(
                    str(e),
                    "You can still read your documents and use both lists. Try again shortly.",
                ),
                error=str(e),
            )
        if result.intent == "medical_decision":
            return decision()
        chosen = [candidates[k] for k in result.ids if candidates[k] in eligible]
        template = result.template
        if result.intent == "unsupported":
            return unknown()
        if result.intent == "clarify":
            chosen = interval_evidence(q, chosen) if reconcile else []
    if not chosen:
        return unknown()
    selected, missing = (
        expand(q, chosen, eligible, rows) if reconcile else (chosen, False)
    )
    if not selected:
        return unknown()
    stage("expand")
    check = verify(req, selected, rows) if reconcile else None
    stage("sufficiency")
    if check and check.state == State.UNCLEAR:
        return unknown()
    result = render(q, selected, missing, template, None if baseline else result.intent)
    if check and check.state == State.PARTIAL:
        result["state"] = "unclear"
        result["partial"] = True
        result["heading"] = "What I found"
        result["explanation"] = (
            "The entries below are related, but they don’t answer the whole question."
        )
        if "time" in check.missing and followup(selected):
            result["explanation"] = (
                "The clinic listed "
                + day_label(followup(selected)[0])
                + " for follow-up."
            )
        labels = {
            "administration": "whether the shot was given",
            "interval": "when to repeat the check",
            "frequency": "how often",
            "duration": "how long",
            "measurement": "a reading with its unit",
            "finding": "the test finding",
            "second dated entry": "another dated record to compare",
            "hba1c": "the HbA1c result",
            "status": "the medicine instructions",
        }
        fields = ", ".join(labels.get(field, field) for field in check.missing)
        result["uncertainty"] = (
            f"I couldn’t confirm {fields} from these entries. Please check with your doctor."
        )
        result["suggested_question"] = (
            f"Could we check the missing information together ({fields})?"
        )
    elif check and check.state == State.COMPARE and result["state"] == "supported":
        result["state"] = "compare"
        result["outcome"] = "comparison"
    # A separate, verified general reading aid. Never a personal result or a trend point.
    if result["trend"]:
        guide = next(
            (
                s
                for s in rows
                if s.kind == "leaflet"
                and s.topic
                and not blocked(s.excerpt)
                and has(r"\bhba1c\b", s.excerpt)
                and has("blood sugar|glucose", s.excerpt)
            ),
            None,
        )
        if guide:
            result["guide"] = asdict(guide)
    stage("render")
    return result


def answer(q, model, path=None, baseline=False, *, reconcile=True, profile=None):
    """Keep the selector bounded to one call. Validate again after composition."""
    q = " ".join(unicodedata.normalize("NFKC", q).split())
    if blocked(q):
        return missing("a matching entry").output()
    factual = split_request(q)
    request = interpret(factual or q)
    ask = request.question
    if not strip_lookup(ask) and (
        (request.decision and not recorded_list(ask))
        or has(
            r"\b(?:which|what|how much).{0,30}(?:taking now|take now|dose today|do i take)|\b(?:is it safe|advise me|give me a diagnosis|what should i do|can i stop|should i start|do i need)\b",
            ask,
        )
    ):
        return decision()
    if (
        request.ambiguous
        or (
            has(r"\b(?:better|improv\w*|worse)\b", ask)
            and not request.subjects
            and not tokens(ask).intersection(
                {
                    "pressure",
                    "sugar",
                    "swelling",
                    "medicine",
                    "fatigue",
                    "cholesterol",
                    "eye",
                    "kidney",
                    "thirst",
                }
            )
            and not has("diabet|weigh|pain|symptom", ask)
        )
        or has(
            r"^(?:am i|is it|did it|has it|is that|was it)\s+(?:any |getting |doing )?(?:better|worse|improved|higher|lower|working|normal)(?: now| yet)?[?.! ]*$",
            ask,
        )
    ):
        return Brief(
            "Which record?",
            "Which test, symptom or visit do you mean?",
            outcome="clarify",
        ).output()
    with connection(path) as db:
        stamp = epoch(db)
        rows = list(sources(db))
        count = db.execute("SELECT count(*) FROM passages").fetchone()[0]
        if count != sum(bool(s.doc) for s in rows):
            return response(
                "unavailable",
                "Record verification failed",
                "Check the original import with scripts/verify.py before trying again.",
                error="integrity",
            )

    if not rows:
        return response(
            "unavailable",
            "No records loaded",
            "Import your documents or add a history entry first.",
            error="empty",
        )

    def choose(options):
        options = list({text.casefold(): (s, text) for s, text in options}.values())
        if len(options) == 1 or baseline:
            return options[0]
        # Only same-subject clauses are offered. Keep the full original for the reader.
        items = {
            str(i): f"{s.title} {text[:80]}" for i, (s, text) in enumerate(options[:3])
        }
        t = time.perf_counter()
        selection = model.select(ask, Alternatives(items))
        if profile is not None:
            profile["selector_ms"] = (time.perf_counter() - t) * 1000
            profile.update(getattr(getattr(model, "metrics", None), "last", {}))
        if set(selection.ids) - items.keys():
            raise ModelError("invalid")
        if selection.intent in ("find", "compare") and selection.ids:
            return options[int(selection.ids[0])]
        # Only already verified direct matches reach this disambiguator.
        return options[0]

    try:
        result = compose(request, rows, choose) if reconcile else None
    except ModelError as e:
        return response(
            "unavailable",
            "I couldn’t finish checking",
            "Check the local model and try again.",
            error=str(e),
        )
    if result:
        a = result.output()
    else:
        a = _lookup(request, rows, model, baseline, reconcile, profile)
        if a["state"] in ("supported", "compare"):
            src = a["sources"]
            notes = [s for s in src if s["note"]]
            if len(notes) == len(src):
                a.update(
                    lead="You wrote: " + short(notes[0]["excerpt"]),
                    outcome="history",
                    uncertainty="",
                    suggested_question="What should we discuss about my note?",
                )
            else:
                a["lead_sources"] = [s["id"] for s in src if s["doc"]]
                docs = [s for s in src if s["doc"]]
                s = docs[-1] if has(r"\b(?:last|latest|recent)\b", ask) else docs[0]
                a["lead"] = (
                    f"{s['label']} · {day_label(s['date'])}: {short(s['excerpt'])}"
                )
                if a["state"] == "compare" and len(docs) > 1 and docs[-1] != s:
                    last = docs[-1]
                    a["lead"] += (
                        f" — {day_label(last['date'])}: {short(last['excerpt'])}"
                    )
                if a["uncertainty"].startswith("Your doctor can help explain"):
                    a["uncertainty"] = ""
                if a["suggested_question"] in TEMPLATES.values():
                    a["suggested_question"] = (
                        "Can we review what changed between these entries?"
                        if a["state"] == "compare"
                        else ""
                    )
        elif a.get("partial"):
            a.update(lead=a["explanation"], outcome="partial")
        elif a["state"] == "unclear" and not a["sources"]:
            subject = next(iter(request.subjects or request.attributes), None)
            if subject:
                a = missing("the requested " + subject + " information").output()

    if factual:
        boundary = "Your doctor needs to make the treatment decision."
        if a["state"] != "unavailable":
            a.update(
                outcome="mixed",
                lead=a["lead"] + " " + boundary,
                suggested_question="How should I follow my treatment plan now?",
            )
    with connection(path) as db:
        live = {s.id: s for s in sources(db)}
        if stamp != epoch(db) or any(
            s["id"] not in live or asdict(live[s["id"]]) != s
            for s in a["sources"] + ([a["guide"]] if a["guide"] else [])
        ):
            raise Changed()
    return a
