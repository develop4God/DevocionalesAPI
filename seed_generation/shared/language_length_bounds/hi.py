from .base import LengthBounds

# Derived from the published 2025 + 2026 hi_HIOV corpus (365 entries each,
# 730 combined): reflexion median 1545 / p5-p95 1291-1903 chars (bounds set at ~p2-p98) (~314 words,
# median 3 paragraphs, 86% multi-paragraph), oracion median 719 / p5-p95
# 471-964 chars (~147 words). The 2027 gemma4:26b run generated under the
# Latin default (900-1350) came out at ~1060 chars — about a third shorter
# than readers of the published years are used to — so Hindi gets its own
# bounds instead of inheriting the Latin ones.
LANGS = ("hi",)
BOUNDS = LengthBounds(
    reflexion_min=1250,
    reflexion_max=2000,
    oracion_min=430,
    oracion_max=1020,
    # Gemma undershoots a bare character range, so the word count and the
    # paragraph shape of the published reflexions are stated too.
    avoid_contrast_rule=False,
    style_hint=(
        "Aim for about 310 words in total (never fewer than 260), "
        "written as 3 short paragraphs separated by a blank line."
    ),
)
