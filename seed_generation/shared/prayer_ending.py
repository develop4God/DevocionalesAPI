"""The one check for whether a prayer closes with an accepted "Amen" variant."""

from __future__ import annotations

import re
import unicodedata

# Scripts written without spaces between words: match the ending as a suffix.
_UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


# Optional marks only: Latin/Greek/Cyrillic accents and Arabic vowel signs.
# Other scripts' marks (e.g. Devanagari vowels) are part of the spelling.
_OPTIONAL_MARKS = re.compile(r"[\u0300-\u036f\u064b-\u065f\u0670]")


def _fold(text: str) -> str:
    """Case-, accent- and spacing-insensitive form that keeps every script."""
    decomposed = unicodedata.normalize("NFD", " ".join(text.split()))
    return _OPTIONAL_MARKS.sub("", decomposed).lower()


def _strip_punctuation(text: str) -> str:
    end = len(text)
    while end and unicodedata.category(text[end - 1])[0] in ("P", "Z", "C"):
        end -= 1
    return text[:end]


def ends_with_any(prayer: str, endings: list[str]) -> bool:
    clean = _fold(_strip_punctuation(prayer))
    for ending in endings:
        target = _fold(ending)
        if not clean.endswith(target):
            continue
        before = clean[: -len(target)][-1:]
        if _UNSPACED.search(ending) or not before.isalnum():
            return True
    return False


def count_endings(prayer: str, endings: list[str], tail: int = 120) -> int:
    """How many "Amen" variants close the prayer's last `tail` characters."""
    patterns = []
    for ending in sorted({_fold(e) for e in endings}, key=len, reverse=True):
        pattern = re.escape(ending)
        if not _UNSPACED.search(ending):
            pattern = rf"(?<!\w){pattern}(?!\w)"
        patterns.append(pattern)
    return len(re.findall("|".join(patterns), _fold(prayer[-tail:])))
