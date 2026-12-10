"""Clause-aware chunking for Sri Lankan gazette-style regulations."""
import re
from collections.abc import Iterator

from .schemas import Category, Chunk, DocumentManifest

NOISE = re.compile(
    r"GAZETTE EXTRAORDINARY OF THE|[\u0D80-\u0DFF]{2,}.*\d{4}\.\d{2}\.\d{2}"
    r"|^\s*\d{1,3}\s?A\s*$|^\s*PART I : Sec")
REGULATION = re.compile(r"^\s*(\d{1,3})\.(?:\s+|$)")
PART = re.compile(r"^\s*PART\s+[IVXL]+\s*$")
SCHEDULE = re.compile(r"^\s*SCHEDULE\s+(\d+)\s*$")
SUBCLAUSE = re.compile(r"^\s*\(\d+\)")


def clean(page_text: str) -> list[str]:
    lines = (re.sub(r"[ \t\xa0]+", " ", l).strip() for l in page_text.splitlines())
    return [l for l in lines if l and not NOISE.search(l)]


def is_heading(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 5 and all(c.isupper() for c in letters) and len(line) < 90


def split_sections(pages: list[str]) -> Iterator[tuple[str | None, str | None, list[tuple[int, str]]]]:
    """Yield (number, title, [(page, line), ...]). Regulation numbers must be
    sequential, so stray lines such as '12. ...' inside a list are not boundaries."""
    number: str | None = None
    title: str | None = None
    body: list[tuple[int, str]] = []
    heading: list[str] = []
    last, schedule = 0, False
    for page, text in enumerate(pages, start=1):
        for line in clean(text):
            reg, sch = REGULATION.match(line), SCHEDULE.match(line)
            new_number = None
            if sch:
                new_number, schedule = f"Schedule {sch[1]}", True
            elif reg and not schedule:
                n = int(reg[1])
                if n == last + 1 or (n == 1 and heading):
                    new_number, last = str(n), n
            if new_number:
                if body:
                    yield number, title, body
                number, body = new_number, []
                if heading:
                    title, heading = " - ".join(heading), []
                body.append((page, line))
            elif PART.match(line) or (is_heading(line) and not schedule):
                heading.append(line)  # belongs to the NEXT section
            else:
                body.extend((page, h) for h in heading)  # not followed by a number
                heading = []
                body.append((page, line))
    body.extend((len(pages), h) for h in heading)
    if body:
        yield number, title, body


def split_long(body: list[tuple[int, str]], max_chars: int) -> Iterator[list[tuple[int, str]]]:
    """Split an oversized regulation only at its own sub-clause boundaries."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    units: list[list[tuple[int, str]]] = []
    for item in body:
        has_subclause = units and any(SUBCLAUSE.match(line) for _, line in units[-1])
        if not units or (SUBCLAUSE.match(item[1]) and has_subclause):
            units.append([])
        units[-1].append(item)
    part: list[tuple[int, str]] = []
    size = 0
    for unit in units:
        unit_size = sum(len(l) + 1 for _, l in unit)
        if part and size + unit_size > max_chars:
            yield part
            part, size = [], 0
        part += unit
        size += unit_size
    if part:
        yield part


def chunk_document(pages: list[str], m: DocumentManifest, max_chars: int = 4000) -> list[Chunk]:
    chunks: list[Chunk] = []
    for number, title, body in split_sections(pages):
        cats: list[Category] = []
        if number and number.isdigit():
            cats = list(dict.fromkeys(
                c for r in m.category_rules
                if r.first <= int(number) <= r.last for c in r.categories))
        for i, part in enumerate(split_long(body, max_chars)):
            text = "\n".join(l for _, l in part)
            if i and number:
                text = f"[Section {number}, continued]\n{text}"
            first, end = part[0][0], part[-1][0]
            chunks.append(Chunk(
                **m.model_dump(include={
                    "document_id", "document_title", "authority", "jurisdiction",
                    "effective_date", "version", "source_url", "verification_status"}),
                chunk_id=f"{m.document_id}:{len(chunks):04d}",
                categories=cats, section_number=number, section_title=title,
                page_number=first, page_end=end, text=text,
                needs_review=len(text) > max_chars or any(
                    first <= p <= end for p in m.review_pages)))
    return chunks
