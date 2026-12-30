"""The one check for whether a prayer closes with an accepted "Amen" variant."""

from __future__ import annotations

import re
import unicodedata

# Scripts written without spaces between words: match the ending as a suffix.
_UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _fold(text: str) -> str:
    """Case- and accent-insensitive form that keeps non-Latin letters."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn").lower()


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
