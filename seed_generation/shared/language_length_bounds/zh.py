from .base import LengthBounds

# Derived from the published 2025 + 2026 zh files (和合本1919 and 新译本, 365
# entries each): reflexion median ~345 / p5-p95 281-438 characters, oracion
# median ~194 / p5-p95 157-240. Chinese carries far more per character than the
# Latin default (900-1350) assumes.
LANGS = ("zh",)
BOUNDS = LengthBounds(
    reflexion_min=280,
    reflexion_max=440,
    oracion_min=155,
    oracion_max=240,
    style_hint=(
        "Write both fields in Simplified Chinese (简体中文). "
        "Write the reflection as one paragraph of about 345 characters. "
        "Do not open with a quotation from the verse or with its reference: start "
        "with an everyday situation, a question to the reader, the setting of the "
        "passage, or a plain statement about God, whichever suits the verse. "
        "Paraphrase the verse instead of quoting its wording. "
        "Address God as 你, never 祢 or 您. "
        "The reflection does not have to end with an invitation for today."
    ),
    prayer_hint=(
        "Aim for about 190 characters. Pray together with the reader as 我们. "
        "End with whichever of these closings fits best: 奉耶稣基督的名祷告，阿们。 "
        "奉主耶稣的名祷告，阿们。 在耶稣基督的名里祷告，阿们。"
    ),
)
