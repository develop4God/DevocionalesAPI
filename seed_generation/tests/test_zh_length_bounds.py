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


if __name__ == "__main__":
    unittest.main()
