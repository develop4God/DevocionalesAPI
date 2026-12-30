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
        "Write both fields in Simplified Chinese (简体中文), "
        "and end the prayer with 阿们."
    ),
)
