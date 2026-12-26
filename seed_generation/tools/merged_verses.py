"""
merged_verses.py
────────────────
Some editions print several verses as one block: the database keeps the whole
text in the first verse and leaves the others empty or without a row. Resolve a
reference to the block the reader actually sees, with its real verse range.
"""

from bible_resolver import VerseResolver
from bible_resolver.resolver import Resolution, clean_verse_text, parse_en_ref

# Verses that critical-text editions leave out. They look like merged verses in
# the database (empty), but their neighbours do not contain their text.
OMITTED_VERSES = {
    "Matthew": {(17, 21), (18, 11), (23, 14)},
    "Mark": {(7, 16), (9, 44), (9, 46), (11, 26), (15, 28)},
    "Luke": {(17, 36), (23, 17)},
    "John": {(5, 4)},
    "Acts": {(8, 37), (15, 34), (24, 7), (28, 29)},
    "Romans": {(16, 24)},
}


def resolve_whole_block(resolver: VerseResolver, cita_en: str) -> Resolution:
    """Like ``resolver.resolve``, widened to cover merged verse blocks."""
    parsed = parse_en_ref(cita_en)
    book = parsed and resolver.books_sot.get(parsed[0])
    if not book:
        return resolver.resolve(cita_en)
    book_en, chapter, start, end = parsed

    resolver.cursor.execute(
        "SELECT verse, text FROM verses WHERE book_number=? AND chapter=?",
        (book, chapter),
    )
    rows = {verse: clean_verse_text(text or "") for verse, text in resolver.cursor}
    filled = [verse for verse, text in sorted(rows.items()) if text]
    omitted = {v for c, v in OMITTED_VERSES.get(book_en, ()) if c == chapter}
    cited = [v for v in filled if start <= v <= end]

    if not rows.get(start):
        if start in omitted:
            if not cited:
                return resolver.resolve(cita_en)
            start = cited[0]
        elif start in rows or cited or start == max(rows, default=0) + 1:
            start = max((v for v in filled if v < start), default=start)
    last_row = max(rows, default=0)
    while end < last_row and not rows.get(end + 1) and end + 1 not in omitted:
        end += 1

    text_range = [v for v in filled if start <= v <= end]
    if not text_range:
        return resolver.resolve(cita_en)
    first, last = start, text_range[-1]
    lookup = f"{book_en} {chapter}:{first}" + (f"-{last}" if last > first else "")
    cita, texto, err = resolver.resolve(lookup)
    if err:
        return Resolution(None, None, err)
    verses = f"{start}-{end}" if end > start else str(start)
    return Resolution(f"{cita.rsplit(' ', 1)[0]} {chapter}:{verses}", texto, None)
