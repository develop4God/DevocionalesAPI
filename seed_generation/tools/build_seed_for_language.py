"""
build_seed_for_language.py
────────────────────────────
Takes an existing English seed file (citations + tags, no generated
content) and re-resolves every citation against a target-language
Bible DB, producing a seed file in the same date/shape but with native
citations and verse text.

Usage (--db accepts a local .gz directly; see seed_generation/Bibles/README.md
for where to get one):
  python build_seed_for_language.py \\
      --source-seed seed_generation/2027/seeds/EN/seed_en_KJV_for_2027.json \\
      --db /home/develop4god/Projects/bible_versions/es/RVR1960_es.SQLite3.gz \\
      --lang es \\
      --out seed_generation/2027/seeds/ES/seed_es_RVR1960_for_2027.json
"""

import argparse
import json
import re

from bible_resolver import VerseResolver
from bible_resolver.book_name_normalizer import normalize_title
from bible_resolver.resolver import parse_en_ref

from seed_generation.shared.generation_core import (
    build_devotional_seed_entry,
    translate_tags,
)
from seed_generation.tools.merged_verses import resolve_whole_block

# Some MyBible-format DBs (e.g. RVR1960_es, ARC_pt) store Gospel/epistle
# long_names with a denominational "S." (San/Santo/São) prefix — "S. Mateo",
# "S.Juan", "1 S. Pedro" — that real citations don't use. The prefix can sit
# either at the very start ("S. João") or right after a leading book number
# ("1 S. Pedro"), so both positions must be matched. Stripped here rather
# than in bible_resolver, which is shared with devocionales-json.
_S_PREFIX = re.compile(r"^(\d\s+)?S\.\s*")


def _strip_s_prefix(cita: str) -> str:
    return _S_PREFIX.sub(lambda m: m.group(1) or "", cita)


def drop_unmatched_brackets(texto: str) -> str:
    """Remove brackets whose partner is in another verse (textual-variant notes
    that span verses), keeping the complete pairs that editions print."""
    unmatched, opened = set(), []
    for i, char in enumerate(texto):
        if char == "[":
            opened.append(i)
        elif char == "]":
            if opened:
                opened.pop()
            else:
                unmatched.add(i)
    unmatched.update(opened)
    if not unmatched:
        return texto
    return "".join(c for i, c in enumerate(texto) if i not in unmatched).strip()


# Chinese editions split some textual notes across verses, so a verse can carry
# only the start or the end of one. Complete notes are printed text and stay.
_SPLIT_NOTE_PATTERNS = (
    re.compile(r"[（﹙][^）﹚]*(?:抄本|古卷)[^）﹚]*$"),  # note starts here
    re.compile(r"^节：[^﹚）]*[﹚）]\s*"),  # note ends here
    re.compile(r"^〔有古卷在此有[^〕]*〕」?\s*"),  # omitted verse: only its note
)


def drop_split_variant_notes(texto: str) -> str:
    for pattern in _SPLIT_NOTE_PATTERNS:
        texto = pattern.sub("", texto)
    return texto.strip()


def _clean_verse_text(texto: str) -> str:
    return _capitalize_first_letter(
        drop_split_variant_notes(drop_unmatched_brackets(texto))
    )


_VERSE_RANGE = re.compile(r"^(.*\d):(\d+)-(\d+)$")


def _drop_omitted_leading_verses(resolver: VerseResolver, cita_en: str) -> str:
    """Start a range after verses that hold only a textual note."""
    match = _VERSE_RANGE.match(cita_en)
    if not match:
        return cita_en
    chapter, first, last = match[1], int(match[2]), int(match[3])
    start = first
    while start < last:
        _, texto, err = resolve_whole_block(resolver, f"{chapter}:{start}")
        if err or _clean_verse_text(texto):
            break
        start += 1
    if start == first:
        return cita_en
    return f"{chapter}:{start}" if start == last else f"{chapter}:{start}-{last}"


def _resolve_clean(resolver: VerseResolver, cita_en: str) -> tuple:
    """(reference used, citation, text, error) for one seed citation."""
    used = _drop_omitted_leading_verses(resolver, cita_en)
    cita, texto, err = resolve_whole_block(resolver, used)
    if not err:
        texto = _clean_verse_text(texto)
        if not texto:
            err = "verse holds only a textual note"
    return used, cita, texto, err


def _capitalize_first_letter(texto: str) -> str:
    """Some DBs (e.g. RVR1960_es) store verses that grammatically continue
    from the previous verse in lowercase. Each verse is shown standalone
    in the seed, so its displayed text should start capitalized."""
    if not texto:
        return texto
    return texto[0].upper() + texto[1:]


# Languages whose published devotionals cite each edition's own book title
# ("Mga Taga-Roma" in MBB05, "Roma" in ASND), not the resolver's short one.
_DB_TITLE_LANGUAGES = {"fil"}


def use_published_title(
    resolver: VerseResolver, cita_en: str, cita: str, lang: str
) -> str:
    """Swap the book name in ``cita`` for the DB's title where the corpus does."""
    if lang not in _DB_TITLE_LANGUAGES:
        return cita
    book = resolver.books_sot[parse_en_ref(cita_en)[0]]
    resolver.cursor.execute("SELECT long_name FROM books WHERE book_number=?", (book,))
    title = normalize_title(resolver.cursor.fetchone()[0])
    return f"{title} {cita.rsplit(' ', 1)[1]}"


def build_seed(source_seed_path: str, db_path: str, lang: str, out_path: str) -> None:
    with open(source_seed_path, encoding="utf-8") as f:
        source = json.load(f)

    seed = {}
    errors = []

    with VerseResolver(db_path, language=lang) as resolver:
        for date_key in sorted(source):
            entry = source[date_key]

            cita_en = entry["versiculo"]["cita"]
            used, cita, texto, err = _resolve_clean(resolver, cita_en)
            if err:
                errors.append({"date": date_key, "reference": cita_en, "error": err})
                continue
            cita = use_published_title(resolver, used, _strip_s_prefix(cita), lang)

            para_meditar = []
            for p in entry["para_meditar"]:
                r_used, r_cita, r_texto, r_err = _resolve_clean(resolver, p["cita"])
                if r_err:
                    errors.append(
                        {"date": date_key, "reference": p["cita"], "error": r_err}
                    )
                    continue
                para_meditar.append(
                    {
                        "cita": use_published_title(
                            resolver, r_used, _strip_s_prefix(r_cita), lang
                        ),
                        "texto": r_texto,
                    }
                )

            seed[date_key] = build_devotional_seed_entry(
                cita, texto, para_meditar, translate_tags(entry["tags"], lang)
            )

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(seed, f, ensure_ascii=False, indent=2)

    print(f"Wrote {len(seed)} seed entries -> {out_path}")
    if errors:
        print(f"WARNING: {len(errors)} resolution errors:")
        for e in errors:
            print(f"  {e['date']} {e['reference']}: {e['error']}")


def main():
    parser = argparse.ArgumentParser(
        description="Build a target-language seed from an existing English seed"
    )
    parser.add_argument(
        "--source-seed", required=True, help="Path to source English seed JSON"
    )
    parser.add_argument(
        "--db", required=True, help="Path to target-language SQLite Bible DB"
    )
    parser.add_argument(
        "--lang", required=True, help="Target language code, e.g. es, pt"
    )
    parser.add_argument("--out", required=True, help="Output seed file path")
    args = parser.parse_args()

    build_seed(args.source_seed, args.db, args.lang, args.out)


if __name__ == "__main__":
    main()
