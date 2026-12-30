"""One prayer-ending check for every script, including non-Latin ones."""

import unittest

from seed_generation.BATCH.pipeline_shared import _check_prayer_ending
from seed_generation.shared.prayer_ending import ends_with_any
from seed_generation.tools.seed_content_validator import check_prayer_ending


class PrayerEndingTests(unittest.TestCase):
    def test_chinese_needs_the_amen(self):
        for check in (_check_prayer_ending, check_prayer_ending):
            self.assertTrue(check("奉耶稣的名祷告，阿们。", "zh"))
            self.assertTrue(check("奉耶稣的名祷告，阿们！", "zh"))
            self.assertFalse(check("主啊，奉耶稣的名。", "zh"))
            self.assertFalse(check("", "zh"))

    def test_hindi_needs_the_amen(self):
        self.assertTrue(_check_prayer_ending("यीशु के नाम में, आमीन।", "hi"))
        self.assertFalse(_check_prayer_ending("यीशु के नाम में।", "hi"))

    def test_latin_accents_case_and_word_boundary(self):
        self.assertTrue(ends_with_any("En el nombre de Jesús, AMÉN.", ["Amén"]))
        self.assertTrue(ends_with_any("Siya nawa.", ["Siya nawa"]))
        self.assertFalse(ends_with_any("Lamen.", ["Amen"]))
        self.assertFalse(ends_with_any("", ["Amen"]))


if __name__ == "__main__":
    unittest.main()
