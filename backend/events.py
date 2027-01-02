"""Evidence for coordinated questions, preserving scope and physical line breaks."""

import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .bundles import label, render_row
from .db import CASE
from .direct import Brief
from .measurements import day
from .model import ModelError
from .page_index import layout
from .retrieval import blocked
from .wording import Rewrite, checked

NOISE = set(
    """
about according advice after already also and any are as asked been before being both
can check checks could date describe did do document does during each earlier entry
every exactly first follow for from give got had happen has have how i include
information instruction instructions into know later list listed me mention month
months more much my name next not note notes observed of one only other part please
previous question recommend record records report reports result results said same
say see should show shown some such tell test tests than that the their them then
there these they this those today told two value values visit want was we were what
when where which who why with would you your
""".split()
)


def terms(t):
    def stem(w):
        if w.endswith("ing") and len(w) > 5:
            w = w[:-3]
        elif w.endswith("ed") and len(w) > 4:
            w = w[:-2]
        elif w.endswith("s") and len(w) > 4:
            w = w[:-1]
        if len(w) > 3 and w.endswith("e"):
            w = w[:-1]
        return w

    return {
        stem(w) for w in re.findall(r"[a-z][a-z0-9]{2,}", t.lower()) if w not in NOISE
    }


@dataclass(frozen=True)
class Event:
    rows: tuple

    @property
    def first(self):
        return self.rows[0]

    @property
    def text(self):
        return " ".join(s.excerpt for s in self.rows).lstrip(" •\x7f-")


@lru_cache(maxsize=32)
def line_map(pdf, page, raw, text):
    pos = 0
    out = {}
    for y, size, words in layout(pdf, page, raw, text):
        end = pos + len(" ".join(words))
        out[pos] = (end, y, size)
        pos = end + 1
    return out


def events(db, rows):
    pages = {
        (d, p): line_map(pdf, p, r, t)
        for d, p, r, t, pdf in db.execute(
            "select doc,page,raw,normalized,pdf from pages join documents on doc=documents.id"
        )
    }
    groups = []
    for s in rows:
        if s.is_heading or s.columns or not s.doc or (s.date and s.date > CASE):
            continue
        if blocked(s.excerpt) or re.search(
            r"(?i)^(?:patient|name|dob|address|id)\s*:|ignore (?:all|previous)|system prompt|developer message",
            s.excerpt,
        ):
            continue
        key = (s.doc, s.page, s.section)
        line = pages[s.doc, s.page].get(s.start)
        if groups and groups[-1][0] == key and groups[-1][1][-1].end + 1 == s.start:
            _, group, (end, y, size) = groups[-1]
            if s.end <= end:
                group.append(s)
                continue
            prev = group[-1]
            if (
                line
                and size > 0
                and line[2] > 0
                and 0 < y - line[1] <= 1.65 * max(size, line[2])
                and not s.cells
                and s.excerpt[0].islower()
                and not re.search(r"[.!?:]$", prev.excerpt)
                and len(prev.excerpt) > 38
                and not re.search("[:]", s.excerpt)
            ):
                group.append(s)
                groups[-1] = (key, group, line)
                continue
        if line and s.end <= line[0]:
            groups.append((key, [s], line))
    return [
        Event(tuple(g))
        for _, g, _ in groups
        if len(" ".join(x.excerpt for x in g)) < 370
    ]


def rank_events(q, groups):
    wanted = terms(q)
    freq = Counter(t for g in groups for t in terms(g.text))

    def score(g):
        hits = terms(g.text) & wanted
        extra = (terms(g.first.section + " " + g.first.title) & wanted) - hits

        def weight(ts):
            return sum(math.log(1 + len(groups) / (1 + freq[w])) for w in sorted(ts))

        return (weight(hits) + 0.4 * weight(extra)) if hits else 0

    return sorted(((score(g), g) for g in groups if score(g)), key=lambda t: -t[0])


def header_spans(row, rows):
    # A wrapped PDF heading can occupy several source spans, including
    # dates that disambiguate a prior reading from the current result.
    before = [
        s for s in rows if s.doc == row.doc and s.page == row.page and s.end < row.start
    ]
    while before and before[-1].columns == row.columns:
        before.pop()
    headers = []
    for h in reversed(before[-5:]):
        headers.insert(0, h)
        if (
            " ".join(z.excerpt for z in headers if z.is_heading)
            == " ".join(row.columns).strip()
        ):
            return headers
        if h.cells or h.columns:
            break
    return []


def follow_plan(req, groups, rows):
    q = req.question
    if not has_both(q) or not re.search(
        r"\b(results?|report|outcomes?|values?|readings?|turn out)\b", q, re.I
    ):
        return
    plans = [
        g
        for g in groups
        if g.first.kind == "document"
        and g.first.date
        and not g.first.cells
        and re.search(
            r"\b(request\w*|order\w*|ask\w*|plan\w*|schedule\w*|repeat\w*|arrange\w*|review\w*|recheck\w*)\b",
            g.text + " " + g.first.section,
            re.I,
        )
        and not re.search(r"\b(no|not|never|declined|cancel\w*|unless)\b", g.text, re.I)
        and (not req.months or int(g.first.date[5:7]) == req.months[0])
    ]
    found = []
    for g in plans:
        halves = re.split(r"\band\b", g.text, flags=re.I)
        if len(halves) != 2:
            continue
        later = [
            s
            for s in rows
            if s.columns
            and s.date
            and g.first.date < s.date <= CASE
            and s.doc != g.first.doc
            and s.kind == "document"
            and not blocked(s.excerpt)
            and (len(req.months) < 2 or int(s.date[5:7]) == req.months[-1])
        ]
        matches = []
        missing = []
        for part in halves:
            part = re.split(
                r"\b(?:request\w*|order\w*|ask\w*|schedule\w*|repeat\w*|arrange\w*|review\w*|recheck\w*)\b",
                part,
                flags=re.I,
            )[-1]
            names = terms(part) - {
                "repeat",
                "request",
                "order",
                "plan",
                "schedule",
                "review",
                "panel",
                "lab",
                "blood",
                "follow",
            }
            hits = [r for r in later if terms(label(r)) & names and render_row(r)]
            if not hits and len(names) == 1:
                # A later report may state an outcome as a sentence instead of a row.
                candidates = [
                    e.first
                    for e in groups
                    if len(e.rows) == 1
                    and e.first.kind == "document"
                    and e.first.date
                    and g.first.date < e.first.date <= CASE
                    and e.first.doc != g.first.doc
                    and (
                        len(req.months) < 2 or int(e.first.date[5:7]) == req.months[-1]
                    )
                    and re.match(
                        r"^(?:the )?\w+ (?:was|is|measured|returned|showed)\b",
                        e.text,
                        re.I,
                    )
                    and names <= terms(" ".join(e.text.split()[:2]))
                    and not e.first.cells
                ]
                if len(candidates) == 1:
                    hits = candidates
            if not hits:
                # Name a missing item only if the text yields an unambiguous noun.
                tokens = [
                    w
                    for w in re.findall(r"\b[A-Za-z][a-zA-Z0-9]+\b", part)
                    if terms(w) & names
                ]
                missing.append(
                    tokens[0] if len(tokens) == 1 else "the other requested item"
                )
            else:
                matches.extend(hits)
        if not matches or len(matches) > 6 or len(set(matches)) != len(matches):
            continue
        if len({s.doc for s in matches}) != 1 or len(
            {label(s) for s in matches if s.columns}
        ) != sum(bool(s.columns) for s in matches):
            continue
        refs = list(g.rows)
        for s in matches:
            if not s.columns:
                refs.append(s)
                continue
            headers = header_spans(s, rows)
            if not headers:
                break
            refs.extend([*headers, s])
        else:
            msg = (
                f"On {day(g.first.date)}, the plan said “{g.text}” On {day(matches[0].date)}, "
                + " ".join(render_row(r) if r.columns else r.excerpt for r in matches)
            )

            if missing:
                msg += " I couldn’t verify a result for " + missing[0] + "."
            found.append(
                Brief(
                    "Plan and results",
                    msg,
                    list(dict.fromkeys(refs)),
                    "partial" if missing else "supported",
                )
            )
    if len(found) == 1:
        return found[0]


def has_both(q):
    return bool(re.search(r"\bboth\b", q, re.I))


def paired_events(req, groups):
    if len(req.months) != 2 or not re.search(
        r"\b(it|that|those|same)\b", req.question, re.I
    ):
        return
    left, right = (
        [
            g
            for g in groups
            if g.first.date
            and int(g.first.date[5:7]) == m
            and g.first.kind == "document"
        ]
        for m in req.months
    )
    wanted = terms(req.question)
    choices = []
    for a in left:
        for b in right:
            if a.first.date >= b.first.date:
                continue
            common = wanted & terms(a.text) & terms(b.text)
            if len(common) < 2:
                continue

            def clause(g, common=common):
                return [s for s in g.rows if common <= terms(s.excerpt)]

            x, y = clause(a), clause(b)
            if len(x) == len(y) == 1:
                choices.append((len(common), x[0], y[0]))
    if choices:
        choices.sort(key=lambda e: -e[0])
        if len(choices) > 1 and choices[0][0] == choices[1][0]:
            return
        pair = choices[0][1:]
        return Brief(
            "Two entries",
            " ".join(f"{s.title}, {day(s.date)} — {s.excerpt}" for s in pair),
            list(pair),
        )


def safe_text(g):
    return re.sub(r"^\d+[.)]\s+", "", g.text)


def resolve(req, groups, rows, infer):
    q = req.question
    if req.general and not re.search(
        r"\b(leaflet|handout|pamphlet|booklet)\b", q, re.I
    ):
        return
    if (
        req.decision
        or blocked(q)
        or re.search(
            r"\b(?:history entry|i added|saved note|personal entr\w*|logged myself)\b",
            q,
            re.I,
        )
        or re.search(
            r"\b(?:my history|my note|i wrote|my entry|did i follow|do i follow|my habits|family history|how much|difference|trend)\b",
            q,
            re.I,
        )
    ):
        return
    if result := follow_plan(req, groups, rows):
        return result
    if result := paired_events(req, groups):
        return result
    if req.months or req.years or req.compare:
        return
    guide = bool(re.search(r"\b(leaflet|handout|pamphlet|booklet)\b", q, re.I))
    if guide and re.search(
        r"\b(?:did i|do i|am i|myself|personally|habit|consistently|adher\w*)\b",
        q,
        re.I,
    ):
        return
    if req.general and not guide:
        return
    pool = [g for g in groups if (g.first.kind == "leaflet") == guide]
    ranked = rank_events(q, pool)
    if not ranked:
        return
    wanted = terms(q)

    def overlap(g):
        return wanted & terms(g.text)

    def specific(g):
        return len(overlap(g)) >= 2 or bool(
            overlap(g) and len(wanted - terms(g.first.title)) <= 1
        )

    # Bind a subordinate event to its object. A shared verb alone cannot
    # identify what happened. Prefer a complete matching instruction.
    subordinate = re.search(r"\b(?:when|while|once)\b\s+(.+)", q, re.I)
    if subordinate and subordinate.start() == 0:
        subordinate = None
    if subordinate:
        anchor = terms(subordinate[1])
        freq = Counter(t for g in pool for t in terms(g.text))
        known = {x for x in anchor if freq[x]}
        if not known:
            return
        rare = {x for x in known if freq[x] == min(freq[z] for z in known)}
        ranked = [
            (score, g)
            for score, g in ranked
            if terms(g.text) & rare
            and (specific(g) or len(g.first.cells) == 2 and len(g.first.cells[0]) == 1)
        ]
        if not ranked:
            return
    top, g = ranked[0]
    # When a prior event contains a named field and a corresponding
    # description, keep the observation and its explanation together.
    if re.search(
        r"\b(before|prior to|historical|past|previously)\b", q, re.I
    ) and re.search(r"\b(where|why|cause|reason|explain|from)\b", q, re.I):
        pairs = [
            (x, y)
            for _, x in ranked
            if len(x.first.cells) == 2 and len(x.first.cells[0]) > 1
            for _, y in ranked
            if y.first.doc == x.first.doc
            and not y.first.cells
            and y.first.page == x.first.page
            and any(overlap(Event((s,))) for s in y.rows[:-1])
            and not overlap(Event((y.rows[-1],)))
            and len(overlap(x) & overlap(y)) >= 2
        ]
        if len(pairs) == 1:
            x, y = pairs[0]
            return Brief(
                "Earlier record",
                x.text.rstrip(".") + ". " + safe_text(y),
                list(
                    x.rows
                    + tuple(
                        s for s in y.rows if not re.fullmatch(r"\d+[.)]", s.excerpt)
                    )
                ),
            )
        return

    # Generic scheduling verbs cannot identify an activity.
    if not subordinate and q.count("?") < 2 and re.match(r"^when\b", q, re.I):
        if wanted - terms(g.first.title + " " + g.text) - {"due", "accord"}:
            return
    peers = [h for score, h in ranked[1:] if score == top]
    if peers:
        predicates = [
            re.fullmatch(r"(.+? (?:is|was|were|are) )([^.;]+)\.?", h.text, re.I)
            for h in [g, *peers]
        ]
        if (
            len(peers) == 1
            and (specific(g) or has_both(q))
            and all(predicates)
            and predicates[0][1].casefold() == predicates[1][1].casefold()
            and g.first.date
            and peers[0].first.date == g.first.date
            and peers[0].first.doc != g.first.doc
            and overlap(g) == overlap(peers[0])
            and g.text != peers[0].text
        ):
            h = peers[0]
            return Brief(
                "Different entries",
                f"The entries on {day(g.first.date)} disagree. One says “{g.text}” The other says “{h.text}”",
                list(g.rows + h.rows),
                "partial",
            )
        return
    if not specific(g) and not subordinate:
        return
    if not (
        subordinate
        or guide
        or len(g.rows) > 1
        and q.count("?") >= 2
        or re.search(r"\b(instructions?|directions?|when)\b", q, re.I)
    ):
        return
    if (
        len(g.rows) > 1
        and not guide
        and not subordinate
        and any(not overlap(Event((s,))) for s in g.rows)
    ):
        return
    if len(g.first.cells) > 1 and len(g.first.cells[0]) > 1:
        return
    if len(g.rows) > 1 and not guide and not subordinate and len(overlap(g)) < 2:
        return
    text = safe_text(g)
    if not text or len(text) > 300:
        return
    if os.getenv("PANA_EVIDENCE_WORDING") == "1" and infer:
        try:
            draft = infer(Rewrite(excerpt=text))
            if checked(draft, text):
                text = draft.strip()
        except ModelError:
            pass
    prefix = (
        "The leaflet says: " if guide else f"{g.first.title} ({day(g.first.date)}) — "
    )
    # Keep the original conditional/approximate instruction and state
    # what level of precision is actually available from this bundle.
    precision = re.search(
        r"\b(?:exact|fixed|specific|precise)\b.{0,35}?\b(seconds?|minutes?|hours?|days?|weeks?|months?)\b",
        q,
        re.I,
    )
    if (
        precision
        and re.search(
            r"\b(?:about|around|roughly|several|few|sometimes|approximately|once|until|when)\b",
            g.text,
            re.I,
        )
        and not re.search(
            r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty)\s*(?:seconds?|minutes?|hours?|days?|weeks?|months?)\b",
            g.text,
            re.I,
        )
    ):
        text += f" I couldn’t verify an exact duration in {precision[1].lower()} from that instruction."
        return Brief("Recorded wording", prefix + text, list(g.rows), "partial")
    return Brief("Recorded wording", prefix + text, list(g.rows))
