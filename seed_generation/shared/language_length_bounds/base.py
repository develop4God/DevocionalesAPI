from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LengthBounds:
    reflexion_min: int
    reflexion_max: int
    oracion_min: int
    oracion_max: int
    # Optional extra reflexion instruction for a language whose published
    # content has a specific shape (e.g. multi-paragraph). Empty = none.
    style_hint: str = ""
    # Optional extra prayer instruction, same idea as style_hint.
    prayer_hint: str = ""
    # Whether the prompt tells the model to avoid "not X, but Y" contrasts.
    # True keeps the historical prompt. Hindi sets it False: with the rule
    # present gemma4:26b dropped the "नहीं" in ~20% of 2027 HIOV entries
    # (inverting the meaning); without it 0/20 on the same dates.
    avoid_contrast_rule: bool = True


# Derived from real 2025/2026 es/pt content (p5-p95), verified at 98-99.7%
# pass rate against es_NVI, es (RVR1960), pt_ARC, pt_NVI. Scoped to
# Latin-script languages; used as the fallback for any language without its
# own calibrated bounds file in this package.
LATIN_DEFAULT = LengthBounds(
    reflexion_min=900, reflexion_max=1350, oracion_min=550, oracion_max=900
)
