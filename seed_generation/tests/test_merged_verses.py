"""Seed citations follow verses that a Bible edition prints as one block."""

import json
import sqlite3

import pytest
from bible_resolver import VerseResolver

from seed_generation.tools.build_seed_for_language import (
    drop_unmatched_brackets,
    use_published_title,
)
from seed_generation.tools.merged_verses import resolve_whole_block

# (book_number, chapter) -> {verse: text}. "" is a merged or omitted verse.
CHAPTERS = {
    (520, 8): {37: "thirty-seven", 38: "block 38-39"},  # 39 has no row
    (480, 6): {49: "block 49-50", 50: "<pb/>", 51: "fifty-one"},
    (470, 18): {10: "ten", 11: "", 12: "twelve", 13: "thirteen"},
    (500, 11): {3: "block 3-4", 5: "five"},  # 4 has no row in mid-chapter
    (500, 10): {13: "thirteen", 14: "block 14-15", 15: "", 16: "sixteen"},
}
BOOKS = {"Romans": 520, "Mark": 480, "Matthew": 470, "John": 500}


@pytest.fixture
def resolver(tmp_path):
    db = tmp_path / "TEST_fil.SQLite3"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE books (book_number INT, long_name TEXT)")
        conn.execute(
            "CREATE TABLE verses (book_number INT, chapter INT, verse INT, text TEXT)"
        )
        for (book, chapter), verses in CHAPTERS.items():
            for verse, text in verses.items():
                conn.execute(
                    "INSERT INTO verses VALUES (?,?,?,?)", (book, chapter, verse, text)
                )
    books = tmp_path / "bible_books.json"
    entries = {name: {"book_number": number} for name, number in BOOKS.items()}
    books.write_text(json.dumps({"books": entries}))
    with VerseResolver(str(db), books_sot_path=str(books), language="fil") as r:
        yield r


@pytest.mark.parametrize(
    "ref, verses, text",
    [
        ("Mark 6:50", "6:49-50", "block 49-50"),  # second half of a block
        ("Mark 6:49", "6:49-50", "block 49-50"),  # first half of a block
        ("Mark 6:50-51", "6:49-51", "block 49-50 fifty-one"),
        ("Romans 8:38-39", "8:38-39", "block 38-39"),  # no row at chapter end
        ("John 10:14", "10:14-15", "block 14-15"),
        ("John 11:3", "11:3-4", "block 3-4"),
        ("Matthew 18:11-13", "18:12-13", "twelve thirteen"),  # omitted start
        ("Matthew 18:10", "18:10", "ten"),  # omitted next verse is not merged
        ("Mark 6:51", "6:51", "fifty-one"),  # ordinary verse is untouched
    ],
)
def test_citation_matches_the_printed_block(resolver, ref, verses, text):
    cita, texto, err = resolve_whole_block(resolver, ref)
    assert err is None
    assert cita.rsplit(" ", 1)[1] == verses
    assert texto == text


@pytest.mark.parametrize(
    "ref",
    ["Matthew 18:11", "Mark 99:1", "Nobook 1:1", "garbage", "Romans 8:45"],
)
def test_unresolvable_reference_still_reports_an_error(resolver, ref):
    cita, texto, err = resolve_whole_block(resolver, ref)
    assert err
    assert cita is None and texto is None


@pytest.mark.parametrize(
    "language, expected",
    [
        ("fil", "Mga Taga Roma 8:37"),  # published Filipino titles come from the DB
        ("es", "Romanos 8:37"),  # other languages keep the resolver's title
    ],
)
def test_book_title_follows_the_published_corpus(resolver, language, expected):
    resolver.cursor.execute("INSERT INTO books VALUES (520, 'Mga  Taga\u200aRoma')")
    cita = "Romanos 8:37" if language == "es" else "Roma 8:37"
    assert use_published_title(resolver, "Romans 8:37", cita, language) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("lost.] “What do you think", "lost. “What do you think"),
        ("your will.” [", "your will.”"),
        ("evil. [For yours] Amen", "evil. [For yours] Amen"),  # a printed pair stays
        ("] a [b] c [", "a [b] c"),
        ("plain", "plain"),
        ("", ""),
    ],
)
def test_unmatched_brackets_are_removed(text, expected):
    assert drop_unmatched_brackets(text) == expected
