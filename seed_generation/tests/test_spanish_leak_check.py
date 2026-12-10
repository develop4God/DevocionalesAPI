"""
test_spanish_leak_check.py — Spanish-leak check must not flag words that are
also valid in the target language ("nombre" is French: "sans nombre" = countless).
"""

import importlib.util
import unittest
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "validate_devocional_gui.py"
_spec = importlib.util.spec_from_file_location("validate_devocional_gui", _SCRIPT)
_gui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_gui)


class SpanishLeakCheckTests(unittest.TestCase):
    def test_french_nombre_is_not_a_leak(self):
        text = "Tes bienfaits sans nombre."
        self.assertEqual(_gui.check_spanish_leak(text, "fr"), [])

    def test_nombre_is_still_a_leak_in_other_languages(self):
        for lang in ("en", "pt", "de"):
            with self.subTest(lang=lang):
                self.assertEqual(
                    _gui.check_spanish_leak("en tu nombre", lang), ["nombre"]
                )

    def test_other_spanish_words_still_flagged_in_french(self):
        self.assertEqual(_gui.check_spanish_leak("Señor nombre", "fr"), ["Señor"])

    def test_empty_text(self):
        self.assertEqual(_gui.check_spanish_leak("", "fr"), [])


if __name__ == "__main__":
    unittest.main()
