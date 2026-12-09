"""
test_hi_length_bounds.py — Hindi has its own calibrated length bounds, not the Latin default.

The bounds come from the published 2025+2026 hi_HIOV corpus (reflexion p5-p95
1291-1903 chars, oracion 471-964). The 2027 run under the Latin default came out
about a third shorter than that, so Hindi must not fall back to LATIN_DEFAULT.
"""

import unittest

from seed_generation.shared.generation_core import build_prompt
from seed_generation.shared.language_length_bounds import get_length_bounds
from seed_generation.shared.language_length_bounds.base import LATIN_DEFAULT


class HindiLengthBoundsTests(unittest.TestCase):
    def test_hindi_has_its_own_bounds(self):
        self.assertIsNot(get_length_bounds("hi"), LATIN_DEFAULT)

    def test_hindi_bounds_cover_the_published_corpus_range(self):
        b = get_length_bounds("hi")
        self.assertLessEqual(b.reflexion_min, 1291)
        self.assertGreaterEqual(b.reflexion_max, 1903)
        self.assertLessEqual(b.oracion_min, 471)
        self.assertGreaterEqual(b.oracion_max, 964)

    def test_hindi_bounds_are_ordered_and_hint_asks_for_paragraphs(self):
        b = get_length_bounds("hi")
        self.assertLess(b.reflexion_min, b.reflexion_max)
        self.assertLess(b.oracion_min, b.oracion_max)
        self.assertIn("paragraphs", b.style_hint)

    def test_other_languages_are_unchanged(self):
        self.assertIs(get_length_bounds("es"), LATIN_DEFAULT)
        self.assertEqual(get_length_bounds("ar").reflexion_min, 1800)


class ContrastRuleInPromptTests(unittest.TestCase):
    """The 'avoid not X, but Y' rule made gemma4 drop the Hindi 'नहीं'; only Hindi omits it."""

    def test_hindi_prompt_omits_the_contrast_rule_but_keeps_the_hint(self):
        prompt = build_prompt("याकूब 5:7-8", "hi")
        self.assertNotIn("Avoid 'not X, but Y'", prompt)
        self.assertNotIn("State ideas affirmatively", prompt)
        self.assertIn("pastoral tone. Return ONLY a valid JSON", prompt)
        self.assertIn("3 short paragraphs", prompt)

    def test_other_languages_keep_the_historical_prompt_text(self):
        for lang in ("es", "en", "ar"):
            with self.subTest(lang=lang):
                prompt = build_prompt("John 3:16", lang)
                self.assertIn(
                    "Avoid 'not X, but Y' style contrast constructions,", prompt
                )

    def test_rule_defaults_to_on(self):
        self.assertTrue(LATIN_DEFAULT.avoid_contrast_rule)
        self.assertFalse(get_length_bounds("hi").avoid_contrast_rule)


if __name__ == "__main__":
    unittest.main()
