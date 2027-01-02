"""Derive a page-wide index from immutable PDF layout, including older imports."""

import io
import re
from dataclasses import replace
from functools import lru_cache

from pypdf import PdfReader

from .evidence import Source, has, label, sources
from .geometry import Line, bindings
from .ingest import display, normalize, sha

VERSION = 1
COLUMN = r"\b(?:previous|prior|current|today|result|value|reference|normal range|units?|admission|discharge|earlier|last visit|drug|medicine|strength|frequency|dose|site|reaction|finding|route|vaccine|duration|schedule|right eye|left eye)\b"
BREAK = r"(?<=[.!?])\s+(?=[A-Z])"


class InvalidPage(ValueError):
    pass


def layout(pdf, page, raw, text, lines=None):
    # Never infer a position from PDF coordinates alone. Accept geometry only
    # when all glyph runs reconstruct the exact stored normalized page.
    cells = []
    coords = []
    reliable = True
    if pdf.startswith(b"%PDF-"):

        def collect(value, cm, tm, font, size):
            nonlocal reliable
            if part := normalize(value):
                if any(m[1] or m[2] or m[0] <= 0 or m[3] <= 0 for m in (cm, tm)):
                    reliable = False
                coords.append(tm[4] * cm[0] + tm[5] * cm[2] + cm[4])
                y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                cells.append((part, round(y, 1), size))

        try:
            source = PdfReader(io.BytesIO(pdf)).pages[page - 1]
            if source.rotation:
                reliable = False
            source.extract_text(visitor_text=collect)
        except Exception:
            # Unsupported positioning operators still have a verified text layer.
            cells.clear()
    if not cells or " ".join(c[0] for c in cells) != text:
        reliable = False
        cells = [
            (normalize(t), i, 0) for i, t in enumerate(raw.splitlines()) if normalize(t)
        ]
    rows = []
    for part, y, size in cells:
        if not rows or rows[-1][0] != y:
            rows.append((y, size, []))
        rows[-1][2].append(part)
    if reliable and lines is not None:
        start = pos = 0
        for y, _, parts in rows:
            end = start + len(" ".join(parts))
            lines[start, end] = Line(
                tuple(parts), tuple(coords[pos : pos + len(parts)]), y
            )
            pos += len(parts)
            start = end + 1
    grouped = []
    for y, size, parts in rows:
        if (
            grouped
            and len(parts) == len(grouped[-1][2]) == 1
            and size == grouped[-1][1]
        ):
            last = grouped[-1][2][0]
            if (
                len(last) > 38
                and not re.search(r"[.!?:]$", last)
                and re.match(r"^[a-z]", parts[0])
                and not re.match(r"^.{1,20}:", parts[0])
            ):
                grouped[-1][2][0] += " " + parts[0]
                continue
        grouped.append((y, size, parts))
    return grouped


@lru_cache(maxsize=64)
def parse(version, doc, title, kind, date, page, raw, text, digest, pdf, pdf_digest):
    if normalize(raw) != text or sha(text.encode()) != digest or sha(pdf) != pdf_digest:
        raise InvalidPage()
    lines = {}
    rows = layout(pdf, page, raw, text, lines)
    offset = 0
    section = ""
    header = ()
    spans = []

    def append(a, b, columns=(), cells=(), heading=False):
        fragment = display(text[a:b])
        if not fragment.strip():
            return
        uid = f"p{version}:{doc}:{page}:{a}:{b}:{digest[:12]}"
        spans.append(
            Source(
                uid,
                kind,
                title,
                date,
                fragment,
                label(title, fragment),
                doc,
                page,
                a,
                b,
                context=" ".join(columns) or section,
                section=section,
                columns=columns,
                cells=cells,
                is_heading=heading,
            )
        )

    for i, (_, size, parts) in enumerate(rows):
        row = " ".join(parts)
        end = offset + len(row)
        if text[offset:end] != row:
            raise InvalidPage()
        cells = tuple(parts) if len(parts) > 1 else ()
        # Plain text tables without coordinates also occur in text-only imports.
        if (
            not cells
            and has(COLUMN, row)
            and len(re.findall(COLUMN, row, re.I)) >= 2
            and not re.search(r"[\d.!?:]", row)
        ):
            cells = tuple(row.split())
        next_width = next(
            (len(cs) for _, _, cs in rows[i + 1 : i + 4] if len(cs) > 1), 0
        )
        is_header = (
            len(cells) >= 2
            and any(has(COLUMN, c) for c in cells)
            and not any(
                re.match(r"^\d", c) and not re.search(r"\d{4}", c) for c in cells
            )
            and not has(
                r"\b(?:given|received|administered|discussed|not|denies)\b", row
            )
            and (
                sum(has(COLUMN, c) for c in cells) >= 2
                or len(cells) >= 3
                and next_width == len(cells)
            )
        )
        # Candidate blank corner. Bindings require exact verified geometry below.
        if (
            not is_header
            and len(parts) >= 2
            and next_width == len(parts) + 1
            and (offset, end) in lines
            and all(re.fullmatch(r"[A-Za-z][A-Za-z -]*", v) for v in parts)
        ):
            is_header = True
        if is_header:
            # Some table headings wrap onto a second baseline.
            if header and len(header) + len(cells) == next_width:
                header = header + cells
            else:
                header = cells
            append(offset, end, heading=True)
        else:
            if header and not cells:
                candidate = tuple(row.rsplit(maxsplit=len(header) - 1))
                if len(candidate) == len(header) and re.search(r"\d", row):
                    cells = candidate
            if not cells and (not next_width or len(row) > 38):
                header = ()
            if cells:
                append(offset, end, header if len(cells) == len(header) else (), cells)
            else:
                heading = (
                    len(row) <= 65
                    and not re.search(r"[\d.?!]", row)
                    and (
                        row.isupper()
                        or row.endswith(":")
                        or (i + 1 < len(rows) and size > rows[i + 1][1])
                        or has(
                            r"^(?:history|findings|assessment|plan|instructions|symptoms|impression|medication[s]?|allergies|examination|recommendations|side effects|results|family history|advice)$",
                            row,
                        )
                    )
                )
                if heading:
                    section = row.rstrip(":")
                # Retain wrapped prose and the governing negation or attribution.
                start = offset
                for cut in re.finditer(BREAK, row):
                    append(start, offset + cut.start())
                    start = offset + cut.end()
                append(start, end, heading=heading)
        offset = end + 1
    if offset != len(text) + 1:
        raise InvalidPage()
    linked = bindings(spans, lines)
    spans = [replace(s, columns=linked[s.id]) if s.id in linked else s for s in spans]
    # Retain the original line IDs for saved links. Add a verifiable, contiguous
    # row for a wrapped unit followed by a separate reference cell. Only use
    # the layout when the intact rows on both sides agree on the header.
    for left, row, suffix, reference, right in zip(
        spans, spans[1:], spans[2:], spans[3:], spans[4:]
    ):
        cols = left.columns
        if not (
            cols
            and cols == right.columns
            and len(cols) == len(row.cells) + 1
            and len(cols) >= 4
            and not row.columns
            and has(r"\bunits?\b", cols[-2])
            and has("reference|range|normal", cols[-1])
            and not (
                suffix.cells
                or reference.cells
                or suffix.is_heading
                or reference.is_heading
            )
            and re.fullmatch(r"[a-zA-Zµ²³0-9/^]{1,6}", suffix.excerpt)
            and re.search(r"\d", reference.excerpt)
            and len(reference.excerpt) < 40
        ):
            continue
        unit = row.cells[-1] + " " + suffix.excerpt
        append(
            row.start, reference.end, cols, (*row.cells[:-1], unit, reference.excerpt)
        )
        spans[-1] = replace(spans[-1], section=row.section)
    # Include the adjacent event header in the highlight while retaining
    # the original cell-only ID for saved links.
    for heading, row in zip(spans[:], spans[1:]):
        if (
            heading.is_heading
            and row.columns
            and heading.end + 1 == row.start
            and " ".join(row.columns) == heading.excerpt
            and has("admission|arrival", heading.excerpt)
            and has("discharge|departure", heading.excerpt)
        ):
            append(heading.start, row.end, row.columns, row.cells)
            spans[-1] = replace(spans[-1], section=row.section)
    return tuple(sorted(spans, key=lambda s: (s.start, -s.end)))


def page_sources(db):
    for row in db.execute("""SELECT d.id,d.title,d.kind,d.date,p.page,p.raw,p.normalized,p.digest,d.pdf,d.digest
        FROM pages p JOIN documents d ON d.id=p.doc ORDER BY d.date,d.id,p.page"""):
        yield from parse(VERSION, *row)


def live_sources(db):
    yield from sources(db)
    yield from page_sources(db)
