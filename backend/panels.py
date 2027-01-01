"""Compare matched laboratory panels, keeping results, units and ranges together."""

import re
from collections import defaultdict

from .measurements import day
from .passages import FAMILY
from .reader import has, keys, months, safe
from .relations import amount, column, field_value, reference


def panel_answer(q, turns, rows, reply):
    if has(
        r"\b(?:medicine|dose|treatment|diagnos\w*|safe|should|cause\w*|advi\w*|why|currently|today)\b",
        q,
    ):
        return
    # Bind operands by the two report dates and unambiguous row names.
    groups = defaultdict(lambda: defaultdict(list))
    for s in rows:
        if (
            s.kind == "document"
            and s.date
            and s.cells
            and s.columns
            and column(s, r"^result$")
            and safe(s)
            and not has(FAMILY, s.section)
            and amount(field_value(s))
        ):
            groups[s.date][s.cells[0].casefold()].append(s)
    requested = months(q)
    previous = [
        s
        for g in (turns[-1] if turns else ())
        for s in g.rows
        if s.cells and column(s, r"^result$")
    ]
    linked = {s.cells[0].casefold() for s in previous}
    panel_names = {
        s.section
        for batch in groups.values()
        for values in batch.values()
        for s in values
        if len(keys(s.section)) >= 2 and keys(s.section) <= keys(q)
    }
    if len(panel_names) == 1 and has(
        r"\b(?:chang\w*|fallen|rose|rise|drop\w*|higher|lower|declin\w*|compar\w*|decreas\w*|increas\w*|trend\w*)\b",
        q,
    ):
        stamps = sorted(
            d
            for d, batch in groups.items()
            if any(r.section in panel_names for v in batch.values() for r in v)
        )
        if len(requested) == 1 and has(r"\b(by|until|through|as of)\b", q):
            end = [d for d in stamps if int(d[5:7]) == requested[0]]
            if len(end) != 1:
                return
            stamps = [d for d in stamps if d <= end[0]]
        elif requested:
            stamps = [d for d in stamps if int(d[5:7]) in requested]
        if len(stamps) != 2:
            return
        mode = "panel"
    elif previous and not requested:
        stamps = sorted({s.date for s in previous})
        if len(stamps) != 2:
            return
        if has(r"\b(?:another|other|else|additional)\b", q) and has(
            r"\b(?:decreas\w*|fell|drop\w*|lower|increas\w*|higher|rose)\b", q
        ):
            mode = "other"
        elif (
            len(linked) > 1
            and has(r"\b(?:greatest|biggest|largest|most|maximum)\b", q)
            and has(r"\bpercent\w*|%", q)
        ):
            mode = "rank"
        elif len(linked) > 1 and has(r"\b(?:threshold|reference|range|limit)\w*\b", q):
            mode = "reference"
        elif len(linked) > 1 and has(r"\b(?:numbers?|values?|readings?|figures?)\b", q):
            mode = "numbers"
        else:
            return
    else:
        return
    x, y = stamps
    if x[:4] != y[:4] and not previous:
        return
    if any(year not in (x[:4], y[:4]) for year in re.findall(r"\b(?:19|20)\d\d\b", q)):
        return
    pairs = []
    for k, left in groups[x].items():
        base = k.split(" (")[0]
        right = groups[y].get(k, [])
        if not right and len(left) == 1 and k.endswith(")") and " (" in k:
            right = [
                s
                for s in groups[y].get(base, [])
                if s.section.casefold() == k.split(" (")[1][:-1]
            ]
        if len(left) != 1 or len(right) != 1:
            continue
        a, b = left[0], right[0]
        if mode == "panel" and (
            a.section not in panel_names or b.section not in panel_names
        ):
            continue
        if mode not in ("panel", "other") and k not in linked:
            continue
        u, v = amount(field_value(a)), amount(field_value(b))
        if u[1].replace(" ", "") != v[1].replace(" ", ""):
            continue
        delta = v[0] - u[0]
        if mode == "other":
            if k in linked:
                continue
            if (
                delta >= 0
                if has(r"\b(decreas\w*|fell|drop\w*|lower)\b", q)
                else delta <= 0
            ):
                continue
        if (
            mode == "reference"
            and has(r"\b(?:above|below|threshold)\b", q)
            and not all(
                has(r"^(?:below|above|under|over|[<>])", column(s, r"reference|range"))
                for s in (a, b)
            )
        ):
            continue
        rate = delta * 100 / u[0] if u[0] else None
        pairs.append((a, b, delta, rate))
    if not pairs or mode == "panel" and len(pairs) < 2:
        return
    if mode == "rank":
        pairs = [p for p in pairs if p[3] is not None]
        if len(pairs) < 2:
            return
        pairs.sort(key=lambda p: -abs(p[3]))
    parts = []
    for a, b, delta, rate in pairs:
        label = a.cells[0]
        if mode == "reference":
            details = []
            for s in (a, b):
                clause = column(s, r"reference|range")
                position = reference(amount(field_value(s))[0], clause)
                if not position:
                    break
                details.append(
                    f"{field_value(s)} on {day(s.date)} ({clause} was the stated reference, so this was {position} the range)"
                )
            if len(details) != 2:
                continue
            text = f"For {label}, the results were " + " and ".join(details) + "."
        else:
            direction = (
                "increased"
                if delta > 0
                else "decreased"
                if delta < 0
                else "stayed the same"
            )
            if mode == "rank":
                direction += f" ({abs(rate):.2f}% relative change)"
            text = f"{label} {direction}. The readings were {field_value(a)} on {day(x)} and {field_value(b)} on {day(y)}."
        parts.append((text, (a, b)))
    if not parts:
        return
    refs = tuple(s for _, rs in parts for s in rs)
    if mode == "rank":
        top = [a.cells[0] for a, b, d, r in pairs if abs(r) == abs(pairs[0][3])]
        parts.insert(
            0,
            (
                "Among the measurements listed here, the largest relative change was in "
                + " and ".join(top)
                + ". I used the earlier reading as the baseline.",
                refs,
            ),
        )
    elif mode == "panel" and all(p[2] >= 0 for p in pairs):
        parts.insert(
            0,
            (
                "None of the comparable readings in this section fell between these reports. The numbers alone cannot establish a clinical diagnosis.",
                refs,
            ),
        )
    elif mode == "reference" and len(parts) == 1:
        a, b = parts[0][1]
        if all(
            reference(amount(field_value(s))[0], column(s, r"reference|range"))
            == "within"
            for s in (a, b)
        ):
            parts.insert(
                0,
                (
                    f"Both {a.cells[0]} readings met their printed reference limit.",
                    (a, b),
                ),
            )
    answer = reply(parts, condition="comparison")
    answer["lead"] = answer["explanation"] = "\n\n".join(t for t, _ in parts)
    return answer
