"""Chinese bounds come from the published 2025+2026 zh corpus, not the Latin default."""

import unittest

from seed_generation.shared.generation_core import build_prompt
from seed_generation.shared.language_length_bounds import get_length_bounds


class ChineseLengthBoundsTests(unittest.TestCase):
    def test_bounds_match_published_corpus(self):
        b = get_length_bounds("zh")
        self.assertEqual(
            (b.reflexion_min, b.reflexion_max, b.oracion_min, b.oracion_max),
            (280, 440, 155, 240),
        )

    def test_prompt_asks_for_simplified_chinese(self):
        self.assertIn("简体中文", build_prompt("约翰福音 3:16", "zh"))

    def test_prompt_carries_the_style_rules_from_the_first_test_run(self):
        prompt = build_prompt("约翰福音 3:16", "zh")
        reflexion, oracion = prompt.split("- `oracion`")
        for rule in ("Do not open with a quotation", "one paragraph", "Paraphrase"):
            self.assertIn(rule, reflexion)
        for rule in ("我们", "奉耶稣基督的名祷告，阿们。"):
            self.assertIn(rule, oracion)

    def test_other_languages_get_no_chinese_rules(self):
        self.assertNotIn("Paraphrase", build_prompt("John 3:16", "es"))


if __name__ == "__main__":
    unittest.main()
