"""Conservative check for a table with a blank top-left corner."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Line:
    words: tuple[str, ...]
    x: tuple[float, ...]
    y: float


def blank_corner(header: Line, body: list[Line], tol=1.0):
    """Return header bindings in source order for an already verified block, or ()."""
    labels = header.words
    if len(labels) < 2 or len(body) < 2 or not (0 < tol <= 2):
        return ()
    if len({v.strip().casefold() for v in labels}) != len(labels):
        return ()
    for line in (header, *body):
        if (
            len(line.x) != len(line.words)
            or not all(v.strip() for v in line.words)
            or not all(isfinite(v) for v in (*line.x, line.y))
            or any(b - a <= 2 * tol for a, b in zip(line.x, line.x[1:]))
        ):
            return ()
    expected = (body[0].x[0], *header.x) if body[0].x else ()
    if not expected or expected[0] >= header.x[0] - 2 * tol:
        return ()
    prev_y = header.y
    for row in body:
        if (
            row.y >= prev_y
            or len(row.x) != len(expected)
            or any(abs(a - b) > tol for a, b in zip(row.x, expected))
        ):
            return ()
        prev_y = row.y
    # Position zero is a row label, not a literal heading from the document.
    return tuple((row.words[0], tuple(zip(labels, row.words[1:]))) for row in body)


def bindings(spans, lines):
    """Bind an exact indexed header only to its uninterrupted data block."""
    result = {}
    for i, head in enumerate(spans):
        line = lines.get((head.start, head.end))
        if (
            not line
            or " ".join(line.words) != head.excerpt
            or not head.is_heading
            or len(line.words) < 2
        ):
            continue
        rows = []
        body = []
        prev = head
        for row in spans[i + 1 :]:
            if row.is_heading or row.section != head.section or not row.cells:
                break
            hit = lines.get((row.start, row.end))
            if not hit or hit.words != row.cells or prev.end + 1 != row.start:
                rows.clear()
                break
            rows.append(row)
            body.append(hit)
            prev = row
        if rows and blank_corner(line, body):
            for row in rows:
                result[row.id] = ("", *line.words)
    return result
