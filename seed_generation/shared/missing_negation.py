"""
missing_negation.py — Detects a dropped negation before a contrastive "but rather".

Local LLMs writing Hindi devotionals sometimes emit "X केवल एक विचार है, बल्कि Y"
(literally "X is only an idea, but rather Y") with the "नहीं" lost, which inverts
the meaning. A "बल्कि" clause with no negation marker earlier in the same
sentence is flagged. Only languages listed in _RULES are checked.
"""

import re
from typing import Optional

# lang -> (contrast word, negation tokens that may legitimately precede it)
_RULES = {
    "hi": ("बल्कि", frozenset({"नहीं", "नही", "न", "ना", "मत", "बिना", "बजाय", "बजाए"})),
}
_SENTENCE_RE = re.compile(r"[^।.!?]+")
_TOKEN_RE = re.compile(r"[^\s,;:()\"'“”‘’]+")


def find_missing_negation(text: str, lang: str) -> Optional[str]:
    """Return the first sentence with a contrast word but no earlier negation, else None."""
    rule = _RULES.get(lang)
    if rule is None:
        return None
    contrast, negations = rule
    for sentence in _SENTENCE_RE.findall(text):
        if contrast not in sentence:
            continue
        before = sentence.split(contrast)[0]
        if not negations & set(_TOKEN_RE.findall(before)):
            return sentence.strip()
    return None
