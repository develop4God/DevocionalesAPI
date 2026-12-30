"""The one check for whether a prayer closes with an accepted "Amen" variant."""

from __future__ import annotations

import re
import unicodedata

# Scripts written without spaces between words: match the ending as a suffix.
_UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


# Optional marks only: Latin/Greek/Cyrillic accents and Arabic vowel signs
# (not hamza or madda, which change the word).
# Other scripts' marks (e.g. Devanagari vowels) are part of the spelling.
_OPTIONAL_MARKS = re.compile(r"[\u0300-\u036f\u064b-\u0652\u0656-\u065f\u0670]")


# Accepted as a closing, but also an ordinary word ("faithful"), so a second
# occurrence does not mean the closing was doubled.
_NOT_COUNTED = frozenset({"أمين"})

# Also ordinary wording ("may it be"), so it is only counted as a closing when it
# sits right next to another one.
_ORDINARY_WHEN_APART = frozenset({"siya nawa"})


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
    counted = [e for e in endings if e not in _NOT_COUNTED]
    for ending in sorted(counted, key=len, reverse=True):
        pattern = re.escape(_fold(ending))
        # Test the unfolded ending: NFD splits Hangul outside the unspaced ranges.
        if not _UNSPACED.search(ending):
            pattern = rf"(?<!\w){pattern}(?!\w)"
        patterns.append(pattern)
    text = _fold(prayer[-tail:])
    found = list(re.finditer("|".join(dict.fromkeys(patterns)), text))

    def touches(a: re.Match, b: re.Match) -> bool:
        return not any(c.isalnum() for c in text[a.end() : b.start()])

    return sum(
        match.group() not in _ORDINARY_WHEN_APART
        or (i > 0 and touches(found[i - 1], match))
        or (i + 1 < len(found) and touches(match, found[i + 1]))
        # The last words of the prayer are its closing.
        or not any(c.isalnum() for c in text[match.end() :])
        for i, match in enumerate(found)
    )
