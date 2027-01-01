"""Small-corpus retrieval. Hints affect rank, never the underlying source text."""

import calendar
import math
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from .bundles import render_row
from .db import CASE
from .events import Event, events, header_spans, terms
from .retrieval import blocked

MONTHS = {calendar.month_name[i].lower(): i for i in range(1, 13)}
STOP = (
    set(
        "did was ask mean meant just now still again doctor clinic visit tell get got give about same both how where what when whom want much long also another other one else write wrote written down number number value detail happen found any has had were then say said our which its them they their than would been take taken over".split()
    )
    | MONTHS.keys()
)
REFERENCE = r"\b(that|this|those|these|there|them|both|it|other|earlier|before|again|instead|meant|same|about|then)\b"


def has(pattern, text):
    return re.search(pattern, text, re.I)


OMIT = terms(" ".join(STOP))


def keys(q):
    # Resolve inflections that the generic stemmer skips on short words.
    return (
        terms(re.sub(r"\b(eyes|ears|legs|arms)\b", lambda m: m[0][:-1], q, flags=re.I))
        - OMIT
    )


def months(q):
    return list(
        dict.fromkeys(MONTHS[w] for w in re.findall("[a-z]+", q.lower()) if w in MONTHS)
    )


def month(s):
    return int(s.date[5:7]) if s.date else 0


def named_topic(q):
    """Remove question framing and quantity units, keeping the subject."""
    return keys(q) - keys(
        "how much many amount difference more less fewer higher lower longer shorter change reduction "
        "drop increase compare between approximately roughly per day week daily weekly "
        "every drinking drank having eating minutes hours bottles cups cans glasses "
        "mugs servings portions originally earliest latest visited"
    )


def resolve(q, history):
    if not history:
        return q
    prior = history[-1]
    # A corrected side supersedes the previous side, not the subject.
    side = re.findall(r"\b(left|right)\b", q.lower())
    if (
        len(side) == 1
        and has(r"\b(left|right)\b", prior)
        and has(r"\b(one|meant|instead|side|and)\b", q)
    ):
        return re.sub(r"\b(left|right)\b", side[0], prior, flags=re.I) + " / " + q
    # A request for a difference is often a complete sentence with no
    # repeated topic. Recover the visits, but do not borrow a new subject.
    comparison = has(
        r"\b(?:fewer|less|more|longer|shorter|difference|how (?:much|many) (?:higher|lower)|by how much)\b",
        q,
    )
    if comparison:
        topic = named_topic(q)
        if not topic or topic <= keys(" ".join(history[-2:])):
            return " ".join(history[-2:])[-430:] + " / " + q

    if not (has(REFERENCE, q) or len(q.split()) <= 3 or has(r"^(so|and|but|no)\b", q)):
        return q
    if (
        has(r"^(what|who|when|why|which|how|where|did|was|is)\b", q)
        and len(keys(q)) >= 2
        and not has(r"\b(it|that|those|there|both|them|other|again)\b", q)
        and not keys(prior) & keys(q)
    ):
        return q
    if len(history) > 1 and len(keys(prior)) < 2:
        prior = history[-2] + " " + prior
    if months(q) or has(r"\b(other|before|earlier)\b", q):
        prior = re.sub(r"\b(" + "|".join(MONTHS) + r")\b", "", prior, flags=re.I)
    return prior[-430:] + " / " + q


@dataclass(frozen=True)
class Hit:
    event: Event
    score: float
    matches: frozenset


def safe(s):
    return not (
        blocked(s.excerpt)
        or (s.date and s.date > CASE)
        or has(
            r"ignore (?:all|previous)|(?:system|assistant|developer)\s*:|https?://|^patient\s*:",
            s.excerpt,
        )
    )


def corpus(db, rows, notes):
    groups = events(db, rows)
    out = []
    seen = set()

    def include(spans):
        if not spans or not all(map(safe, spans)):
            return
        if tuple(s.id for s in spans) in seen:
            return
        seen.add(tuple(s.id for s in spans))
        out.append(Event(tuple(spans)))

    # A layout line can span several printed lines. Keep the original
    # source IDs, and join only an unfinished quantity in this same section.
    sentences = []
    for group in groups:
        if sentences:
            a, b = sentences[-1].rows[-1], group.first
            if (a.doc, a.page, a.section, a.end + 1) == (
                b.doc,
                b.page,
                b.section,
                b.start,
            ) and (
                has(
                    r"\b(?:about|around|roughly|approximately|for|every|up to|at least)$",
                    a.excerpt,
                )
                and re.match(r"\d+(?:\.\d+)?\s+[A-Za-z]", b.excerpt)
                and not a.cells
                and not b.cells
            ):
                sentences[-1] = Event(sentences[-1].rows + group.rows)
                continue
        sentences.append(group)
    for g in sentences:
        spans = []
        for s in g.rows:
            if re.fullmatch(r"\d+[.)]", s.excerpt):
                continue
            if (
                spans
                and spans[-1].excerpt.endswith((".", "!", "?"))
                and not has(
                    r"^(this|it|that|these|if|they|which|however|but|and|because|so)\b",
                    s.excerpt,
                )
                and not (
                    len(spans[-1].excerpt) < 34
                    and has(r"\b(?:last|prior|previous|ago|earlier)\b", s.excerpt)
                )
            ):
                include(spans)
                spans = []
            spans.append(s)
        include(spans)
    covered = {s.id for g in out for s in g.rows}
    for s in [*rows, *notes]:
        if (
            s.id not in covered
            and not s.is_heading
            and (not s.columns or render_row(s))
        ):
            include([s])
    return out, groups


def body(g):
    s = g.first
    return render_row(s) if s.columns else g.text


def rank(q, pool):
    need = keys(q)
    # Expansions are retrieval hints. They never become claims or citations.
    if has(r"\bparents?\b", q):
        need.update(("mother", "father"))
    for family in (
        "occupation employment work job profession employed works",
        "residence reside lives living",
        "commute travel transport travels",
        "frequency often regularly",
    ):
        related = keys(family)
        if need & related:
            need.update(related)
    if "eyesight" in need:
        need.update(("eye", "vision"))
    if not need:
        return []
    parts = [keys(v) for v in re.split(r"(?i)[?;./]|\b(?:and|but|or)\b", q)]
    data = [keys(body(g)) for g in pool]
    freq = Counter(t for bag in data for t in bag)

    def weight(t):
        return math.log(1 + len(pool) / (1 + freq[t]))

    top = []
    dates = months(q)
    for g, bag in zip(pool, data):
        s = g.first
        match = need & bag
        near = {
            t
            for t in need - bag
            if len(t) > 4
            and any(
                len(v) > 4
                and v[:2] == t[:2]
                and SequenceMatcher(None, t, v).ratio() >= 0.78
                for v in bag
            )
        }
        meta = (keys(s.title + " " + s.section + " " + s.label) & need) - match
        if not (match or near or meta):
            continue
        score = (
            sum(weight(t) for t in sorted(match))
            + 0.65 * sum(weight(t) for t in sorted(near))
            + 0.22 * sum(weight(t) for t in sorted(meta))
        )
        score += max([len(x & bag) / len(x) for x in parts if x] or [0])
        score += sum(
            0.6
            for a, b in zip(q.lower().split(), q.lower().split()[1:])
            if a in match and a + " " + b in g.text.lower()
        )
        if dates and month(s) in dates:
            score += 2
        if s.note and has(r"\b(history|wrote|write|my note)\b", q):
            score += 3
        if s.kind == "leaflet" and not has("leaflet|guidance|advice", q):
            score *= 0.65
        top.append(Hit(g, score, frozenset(match | near)))
    return sorted(top, key=lambda h: -h.score)


def search(q, pool):
    ranked = rank(q, pool)
    chosen = []

    def add(h):
        if h and all(
            h.event != x.event and h.event.text != x.event.text for x in chosen
        ):
            chosen.append(h)

    if ranked:
        add(ranked[0])
    for part in re.split(r"(?i)[?;/]|\band (?=what|when|did|was|how|where)", q)[:5]:
        if keys(part):
            add(next((h for h in rank(part, pool) if h.matches), None))
    for m in months(q):
        add(next((h for h in ranked if month(h.event.first) == m and h.matches), None))
    for h in ranked:
        if len(chosen) >= 8:
            break
        add(h)
    return ranked, chosen[:8]


def support(g, rows):
    if g.first.columns:
        return [*header_spans(g.first, rows), *g.rows]
    return list(g.rows)


def live_turns(history, hints, pool):
    """Bind references to live, safe evidence only. Never trust client prose."""
    if not hints or len(history) != len(hints):
        return []
    by_id = {s.id: g for g in pool for s in g.rows}
    return [tuple(dict.fromkeys(by_id[i] for i in ids if i in by_id)) for ids in hints]


def source_request(q):
    return (
        re.fullmatch(
            r"(?i)(?:(?:can|could|would) you |please )?(?:show (?:me )?(?:your |the |both )?(?:sources?|evidence)|where did (?:you (?:find|get|see|read) (?:it|this|that|those)|that come from)|how do you know(?: that)?|which (?:document|report|note|source) (?:was that|says that))[.?! ]*",
            q,
        )
        is not None
    )


def recall(q, turns, rows, reply):
    """Support a follow-up asking to see the basis of the preceding reply."""
    if not turns or not source_request(q):
        return
    if not turns[-1]:
        return reply(
            [
                (
                    "I can’t trace the previous reply to an available passage. Which detail would you like me to check again?",
                    [],
                )
            ],
            condition="clarify",
        )
    facts = turns[-1]
    refs = list(dict.fromkeys(s for g in facts for s in support(g, rows)))
    titles = list(
        dict.fromkeys(s.title + (f" ({s.date})" if s.date else "") for s in refs)
    )
    if len(titles) == 1:
        lead = f"I used the following source for that reply. You can open {titles[0]} to see the exact wording."
    else:
        lead = f"I used {len(titles)} sources for that reply. Open each one below to check the supporting passages."
    return reply([(lead, refs)])
